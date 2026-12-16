from django import forms
from django.db.models import Q
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from accounts.models import Profile, User, normalize_phone

from .models import SQUAD_LIMIT, Team
from .names import NAME_IDEAS

MAX_IMAGE_MB = 4


class NameInput(forms.TextInput):
    """The team name box with a list of respectable name ideas to pick from."""
    def render(self, name, value, attrs=None, renderer=None):
        attrs = {**(attrs or {}), "list": "team-name-ideas", "autocomplete": "off"}
        options = "".join(format_html('<option value="{}">', idea) for idea in NAME_IDEAS)
        return mark_safe(super().render(name, value, attrs, renderer) + f'<datalist id="team-name-ideas">{options}</datalist>')


def _image_ok(image):
    if image and getattr(image, "size", 0) > MAX_IMAGE_MB * 1024 * 1024:
        raise forms.ValidationError(f"الصورة أكبر من {MAX_IMAGE_MB} ميجا.")
    return image


class TeamForm(forms.ModelForm):
    wanted_positions = forms.MultipleChoiceField(label="المراكز اللي يحتاجها الفريق", required=False,
                                                 choices=Profile.Position.choices, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Team
        fields = ("name", "sport", "city", "description", "logo", "cover", "formation", "play_style", "wanted_positions",
                  "max_members", "is_open", "is_public")
        widgets = {
            "name": NameInput(attrs={"placeholder": "مثلاً: اتحاد الحي"}),
            "logo": forms.FileInput(attrs={"accept": "image/*"}),
            "cover": forms.FileInput(attrs={"accept": "image/*"}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "max_members": forms.NumberInput(attrs={"min": 5, "max": SQUAD_LIMIT}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["city"].choices = [("", "اختر المدينة")] + [c for c in self.fields["city"].choices if c[0]]
        self.fields["formation"].choices = [("", "بدون تحديد")] + [c for c in self.fields["formation"].choices if c[0]]
        self.fields["name"].help_text = "محتار؟ اضغط على الخانة وتطلع لك أفكار، وبدّل كلمة \"الحي\" باسم حيّك."

    def clean_logo(self):
        return _image_ok(self.cleaned_data.get("logo"))

    def clean_cover(self):
        return _image_ok(self.cleaned_data.get("cover"))

    def clean_max_members(self):
        value = self.cleaned_data["max_members"]
        if self.instance.pk:
            count = self.instance.memberships.count()
            if value < count:
                raise forms.ValidationError(f"في الفريق {count} لاعب الحين، خل الحد {count} أو أكثر.")
        return value


class InviteForm(forms.Form):
    who = forms.CharField(label="رقم جوال اللاعب أو اسم المستخدم", max_length=40,
                          widget=forms.TextInput(attrs={"dir": "ltr", "placeholder": "05XXXXXXXX أو username"}))

    def clean_who(self):
        value = self.cleaned_data["who"].strip()
        phone = normalize_phone(value)
        match = Q(username__iexact=value.lstrip("@"))
        if phone.startswith("+"):
            match |= Q(phone=phone)
        user = User.objects.filter(match, is_active=True).first()
        if user is None:
            raise forms.ValidationError("ما لقينا لاعب بهالرقم أو الاسم. تأكد إنه مسجّل في كملنا.")
        return user
