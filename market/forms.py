from django import forms
from django.utils import timezone

from accounts.models import SAUDI_CITIES

from .models import (
    CATEGORY_FIELDS, FEATURE_TITLES, FEATURES, KIT_TYPES, PITCH_SIZES, SPORTS, UNITS_BY_CATEGORY, WEEKDAYS, Category, Pricing,
    Service, ServiceRequest,
)

ALL_FEATURES = sorted({key for options in FEATURES.values() for key, _ in options})

# Wording that changes with the category: labels, help and placeholders.
CATEGORY_TEXT = {
    "referee": {"duration_minutes": ("مدة التحكيم (دقيقة)", "مثلاً ٩٠ للمباراة الكاملة، أو ٤٠ لمباراة خماسي."),
                "title": "مثلاً: حكم ساحة لمباريات الخماسي والسباعي",
                "description": "خبرتك في التحكيم، الدوريات اللي حكمتها، ووش يشمل سعرك."},
    "commentator": {"duration_minutes": ("مدة التعليق (دقيقة)", "مدة المباراة اللي تعلّق عليها."),
                    "title": "مثلاً: تعليق حماسي مباشر على مباراتك",
                    "description": "أسلوبك في التعليق، المباريات اللي علّقت عليها، وكيف توصل الصوت للجمهور."},
    "photographer": {"duration_minutes": ("مدة التغطية (دقيقة)", "كم تجلس تصوّر في الملعب."),
                     "delivery_days": ("تسليم الصور خلال (يوم)", ""),
                     "title": "مثلاً: تصوير مباريات بكاميرتين مع ملخص أهداف",
                     "description": "معداتك، أسلوبك في التصوير، ووش يستلم العميل وبأي صيغة."},
    "kit_designer": {"delivery_days": ("تسليم التصميم خلال (يوم)", ""),
                     "title": "مثلاً: تصميم أطقم فرق مع الأسماء والأرقام",
                     "description": "أسلوبك في التصميم، وش يستلم العميل، وهل تنفذ الطباعة أو تسلم التصميم بس."},
    "other": {"duration_minutes": ("المدة المتوقعة (دقيقة)", ""), "delivery_days": ("التسليم خلال (يوم)", ""),
              "title": "مثلاً: تنظيم دوري حي كامل", "description": "وش تقدّم بالضبط، ووش يشمل سعرك."},
}

IMAGE_MAX_BYTES = 5 * 1024 * 1024


class ServiceForm(forms.ModelForm):
    kit_type_choices = forms.MultipleChoiceField(label="أنواع الأطقم اللي تصممها", choices=KIT_TYPES, required=False,
                                                 widget=forms.CheckboxSelectMultiple)
    sport_choices = forms.MultipleChoiceField(label="الرياضات", choices=SPORTS, required=False, widget=forms.CheckboxSelectMultiple)
    day_choices = forms.TypedMultipleChoiceField(label="الأيام اللي تشتغل فيها", choices=WEEKDAYS, coerce=int, required=False,
                                                 widget=forms.CheckboxSelectMultiple, help_text="ما تختار شي = كل الأيام.")
    pitch_choices = forms.MultipleChoiceField(label="أحجام الملاعب", choices=PITCH_SIZES, required=False,
                                              widget=forms.CheckboxSelectMultiple)
    # One field for every category's options; the template shows only the chosen category's group, and clean() keeps
    # only the keys that belong to that category.
    feature_choices = forms.MultipleChoiceField(label="وش تقدّم", choices=[(k, k) for k in ALL_FEATURES], required=False)

    class Meta:
        model = Service
        fields = ("category", "title", "description", "city", "service_area", "pricing", "price", "unit", "duration_minutes",
                  "delivery_days", "photos_count", "revisions", "image")
        widgets = {"description": forms.Textarea(attrs={"rows": 5}), "image": forms.FileInput(attrs={"accept": "image/*"})}

    OPTIONAL = ("duration_minutes", "delivery_days", "photos_count", "revisions")
    FEATURES = FEATURES
    FEATURE_TITLES = FEATURE_TITLES

    def __init__(self, *args, categories=None, **kwargs):
        super().__init__(*args, **kwargs)
        allowed = categories if categories is not None else Category.values
        self.fields["category"].choices = [(v, l) for v, l in Category.choices if v in allowed]
        self.fields["city"].choices = [("", "اختر المدينة")] + [(c, c) for c in SAUDI_CITIES]
        self.fields["price"].required = False
        if self.instance.pk:
            self.initial.setdefault("kit_type_choices", self.instance.kit_type_list)
            self.initial.setdefault("sport_choices", self.instance.sport_list)
            self.initial.setdefault("day_choices", self.instance.day_list)
            self.initial.setdefault("pitch_choices", Service.unpack(self.instance.pitch_sizes))
            self.initial.setdefault("feature_choices", Service.unpack(self.instance.features))

    def chosen_category(self):
        return self.data.get("category") if self.is_bound else (self.initial.get("category") or self.instance.category or "")

    def chosen_features(self):
        if self.is_bound:
            return self.data.getlist("feature_choices") if hasattr(self.data, "getlist") else []
        return self.initial.get("feature_choices") or []

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and hasattr(image, "size") and image.size > IMAGE_MAX_BYTES:
            raise forms.ValidationError("الصورة أكبر من ٥ ميجا.")
        return image

    def clean(self):
        data = super().clean()
        category, pricing, price, unit = data.get("category"), data.get("pricing"), data.get("price"), data.get("unit")
        if category and unit and unit not in UNITS_BY_CATEGORY.get(category, ()):
            self.add_error("unit", "هالوحدة ما تناسب نوع الخدمة.")
        if pricing in (Pricing.FIXED, Pricing.FROM) and price is None:
            self.add_error("price", "حدد السعر، أو اختر «حسب الطلب».")
        used = CATEGORY_FIELDS.get(category, set())
        for field in self.OPTIONAL:  # a referee's listing keeps no photo count, a designer's no match duration
            if field not in used:
                data[field] = None
        allowed = {key for key, _ in FEATURES.get(category, [])}
        data["feature_choices"] = [k for k in data.get("feature_choices") or [] if k in allowed]
        for field in ("kit_type_choices", "sport_choices", "pitch_choices", "day_choices"):
            if field not in used:
                data[field] = []
        return data

    def save(self, commit=True):
        service = super().save(commit=False)
        category = self.cleaned_data["category"]
        data = self.cleaned_data
        service.kit_types = Service.pack(data.get("kit_type_choices") or []) if category == "kit_designer" else ""
        service.sports = Service.pack(data.get("sport_choices") or [])
        service.pitch_sizes = Service.pack(data.get("pitch_choices") or [])
        service.features = Service.pack(data.get("feature_choices") or [])
        service.available_days = Service.pack(sorted(data.get("day_choices") or []))
        if commit:
            service.save()
        return service


class RequestForm(forms.ModelForm):
    options = forms.ModelMultipleChoiceField(label="الإضافات", queryset=None, required=False, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = ServiceRequest
        fields = ("needed_on", "start_time", "duration_minutes", "location", "match", "tournament", "design", "details")
        widgets = {
            "needed_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "details": forms.Textarea(attrs={"rows": 3, "placeholder": "مثلاً: تصوير مباراة خماسي ساعة ونص، ملعب النخبة، الساعة ٩ بالليل."}),
        }

    def __init__(self, *args, service, user, **kwargs):
        super().__init__(*args, **kwargs)
        from kits.services import visible_to
        from matches.models import Match
        from tournaments.models import Tournament

        self.service = service
        self.fields["needed_on"].widget.attrs["min"] = timezone.localdate().isoformat()
        self.fields["options"].queryset = service.options.filter(is_active=True)
        self.fields["options"].label_from_instance = lambda o: o.label
        if not self.fields["options"].queryset.exists():
            del self.fields["options"]
        matches = Match.objects.filter(organizer=user, start__gte=timezone.now()).exclude(status=Match.Status.CANCELLED).order_by("start")
        tournaments = Tournament.objects.filter(organizer=user).exclude(
            status__in=(Tournament.Status.FINISHED, Tournament.Status.CANCELLED)).order_by("starts_on")
        self.fields["match"].queryset = matches
        self.fields["match"].label_from_instance = lambda m: f"{m.display_title} — {timezone.localtime(m.start):%Y-%m-%d %H:%M}"
        self.fields["tournament"].queryset = tournaments
        if not matches.exists():
            del self.fields["match"]
        if not tournaments.exists():
            del self.fields["tournament"]
        if service.category == Category.KIT_DESIGNER:
            from kits.services import can_edit

            designs = [d.pk for d in visible_to(user) if can_edit(user, d)]
            self.fields["design"].queryset = self.fields["design"].queryset.filter(pk__in=designs)
            self.fields["design"].empty_label = "بدون تصميم"
        else:
            del self.fields["design"]
        self.fields["location"].widget.attrs["placeholder"] = "مثلاً: ملعب النخبة، حي النرجس"

    def clean(self):
        data = super().clean()
        match = data.get("match")
        if match is not None:  # an event's own date and time win
            start = timezone.localtime(match.start)
            data["needed_on"], data["start_time"] = start.date(), start.time().replace(second=0, microsecond=0)
            data["duration_minutes"] = data.get("duration_minutes") or int((match.end - match.start).total_seconds() // 60)
            data["location"] = data.get("location") or str(match.stadium)
        tournament = data.get("tournament")
        if tournament is not None and not data.get("location"):
            data["location"] = str(tournament.stadium or tournament.city)
        return data


class QuoteForm(forms.Form):
    price = forms.DecimalField(label="السعر (ر.س)", min_value=0, max_digits=9, decimal_places=2)
    proposed_day = forms.DateField(label="تقترح يوم ثاني؟", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    proposed_time = forms.TimeField(label="الساعة", required=False, widget=forms.TimeInput(attrs={"type": "time"}))
    note = forms.CharField(label="ملاحظة", required=False, max_length=400, widget=forms.Textarea(attrs={"rows": 2}))


SCORE = [("", "—"), *[(str(n), f"{n} ★") for n in range(5, 0, -1)]]


class ReviewForm(forms.Form):
    rating = forms.TypedChoiceField(label="تقييمك العام", choices=SCORE[1:], coerce=int)
    quality = forms.TypedChoiceField(label="جودة الشغل", choices=SCORE, coerce=int, empty_value=None, required=False)
    punctuality = forms.TypedChoiceField(label="الالتزام بالموعد", choices=SCORE, coerce=int, empty_value=None, required=False)
    communication = forms.TypedChoiceField(label="التواصل", choices=SCORE, coerce=int, empty_value=None, required=False)
    comment = forms.CharField(label="رأيك", required=False, max_length=800, widget=forms.Textarea(attrs={"rows": 3}))
