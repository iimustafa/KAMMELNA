"""Saving, copying and sharing jersey designs, with the permission rules in one place."""
import io

from django.core.files.base import ContentFile
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from . import schema
from .models import JerseyDesign

LOGO_MAX_BYTES = 2 * 1024 * 1024
LOGO_MAX_SIDE = 800
PREVIEW_MAX_BYTES = 4 * 1024 * 1024
PREVIEW_MAX_SIDE = 3000
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs


class KitError(Exception):
    pass


# ---------------------------------------------------------------- permissions

def _designer_of(user, design):
    """A jersey designer the design was sent to through a marketplace request."""
    if not user.is_authenticated:
        return False
    from market.models import ServiceRequest

    return ServiceRequest.objects.filter(design=design, service__provider=user).exists()


def can_view(user, design):
    if not user.is_authenticated:
        return False
    if user.pk == design.owner_id or user.is_staff:
        return True
    if design.visibility == JerseyDesign.Visibility.TEAM and design.team_id and design.team.is_member(user):
        return True
    return _designer_of(user, design)


def can_edit(user, design):
    if not user.is_authenticated:
        return False
    if user.pk == design.owner_id:
        return True
    return design.visibility == JerseyDesign.Visibility.TEAM and design.team_id is not None and design.team.is_leader(user)


def visible_to(user):
    from django.db.models import Q

    return JerseyDesign.objects.filter(
        Q(owner=user) | Q(visibility=JerseyDesign.Visibility.TEAM, team__memberships__player=user)
    ).distinct().select_related("team", "owner")


# ---------------------------------------------------------------- images

def _open(upload, max_bytes, label):
    if upload.size > max_bytes:
        raise KitError(f"{label} أكبر من {max_bytes // (1024 * 1024)} ميجا.")
    try:
        upload.seek(0)
        probe = Image.open(upload)
        probe.verify()  # catches truncated or fake files
        upload.seek(0)
        image = Image.open(upload)
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise KitError(f"{label}: الملف مو صورة صالحة.") from error
    if image.format not in ("PNG", "JPEG", "WEBP"):
        raise KitError(f"{label}: استخدم PNG أو JPG أو WEBP.")
    return image


def clean_logo(upload, label="الشعار"):
    """Re-encode an uploaded logo as a small PNG: strips metadata and anything that isn't pixels."""
    image = _open(upload, LOGO_MAX_BYTES, label).convert("RGBA")
    image.thumbnail((LOGO_MAX_SIDE, LOGO_MAX_SIDE))
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return ContentFile(out.getvalue(), name="logo.png")


def clean_preview(upload):
    image = _open(upload, PREVIEW_MAX_BYTES, "صورة المعاينة")
    if image.format != "PNG" or max(image.size) > PREVIEW_MAX_SIDE:
        raise KitError("صورة المعاينة لازم PNG وبمقاس معقول.")
    out = io.BytesIO()
    image.convert("RGBA").save(out, "PNG", optimize=True)
    return ContentFile(out.getvalue(), name="preview.png")


# ---------------------------------------------------------------- saving

def _team_for(user, team_id):
    if not team_id:
        return None
    from teams.models import Team

    team = Team.objects.filter(pk=team_id).first()
    if team is None or not team.is_member(user):
        raise KitError("تقدر تربط التصميم بفريق أنت فيه بس.")
    return team


def save(user, *, design=None, name, config, team_id=None, visibility=JerseyDesign.Visibility.PRIVATE,
         team_logo=None, sponsor_logo=None, use_team_logo=False, remove_team_logo=False, remove_sponsor_logo=False,
         preview=None, preview_back=None):
    """Create (design=None) or update a design. Every input is validated; files are re-encoded before storage."""
    if design is not None and not can_edit(user, design):
        raise KitError("ما تقدر تعدّل هالتصميم.")
    name = " ".join((name or "").split())[:60]
    if not name:
        raise KitError("سمّ التصميم.")
    try:
        config = schema.clean(config)
    except schema.DesignError as error:
        raise KitError(str(error)) from error
    if visibility not in JerseyDesign.Visibility.values:
        raise KitError("اختر مين يشوف التصميم.")
    owner = design.owner if design is not None else user
    team = _team_for(owner if design is not None else user, team_id) if team_id else None
    if visibility == JerseyDesign.Visibility.TEAM and team is None:
        raise KitError("اختر الفريق عشان تشاركه معهم.")

    files = {}
    if team_logo:
        files["team_logo"] = clean_logo(team_logo)
    elif use_team_logo:
        if team is None or not team.is_leader(user):
            raise KitError("شعار الفريق يستخدمه قائد الفريق أو نائبه بس.")
        if not team.logo:
            raise KitError("فريقك ما عنده شعار.")
        with team.logo.open("rb") as handle:
            files["team_logo"] = clean_logo(ContentFile(handle.read(), name="team.png"), "شعار الفريق")
    if sponsor_logo:
        files["sponsor_logo"] = clean_logo(sponsor_logo, "شعار الراعي")
    if preview:
        files["preview"] = clean_preview(preview)
    if preview_back:
        files["preview_back"] = clean_preview(preview_back)

    with transaction.atomic():
        if design is None:
            design = JerseyDesign(owner=user)
        design.name, design.config, design.team, design.visibility = name, config, team, visibility
        design.sport, design.kit_type, design.template = config["sport"], config["kit_type"], config["template"]
        for field in ("team_logo", "sponsor_logo"):
            if (field == "team_logo" and remove_team_logo) or (field == "sponsor_logo" and remove_sponsor_logo):
                if getattr(design, field):
                    getattr(design, field).delete(save=False)
        for field, content in files.items():
            old = getattr(design, field)
            if old:
                old.delete(save=False)
            getattr(design, field).save(content.name, content, save=False)
        design.save()
    return design


def duplicate(user, design):
    if not can_view(user, design):
        raise KitError("ما تقدر تنسخ هالتصميم.")
    copy = JerseyDesign(owner=user, name=f"{design.name} (نسخة)"[:60], sport=design.sport, kit_type=design.kit_type,
                        template=design.template, config=design.config)
    for field in ("team_logo", "sponsor_logo", "preview", "preview_back"):
        source = getattr(design, field)
        if source:
            with source.open("rb") as handle:
                getattr(copy, field).save("copy.png", ContentFile(handle.read()), save=False)
    copy.save()
    return copy


def delete(user, design):
    if user.pk != design.owner_id:
        raise KitError("حذف التصميم لصاحبه بس.")
    for field in ("team_logo", "sponsor_logo", "preview", "preview_back"):
        if getattr(design, field):
            getattr(design, field).delete(save=False)
    design.delete()


def snapshot(design):
    """What a designer receives: the config and the file references at the moment of sending."""
    return {"name": design.name, "config": design.config, "updated_at": design.updated_at.isoformat(),
            "has_team_logo": bool(design.team_logo), "has_sponsor_logo": bool(design.sponsor_logo)}
