from django import forms
from django.forms import BaseModelFormSet, modelformset_factory

from accounts.models import SAUDI_CITIES

from .models import Sport, Stadium, StadiumPhoto, Surface, WorkingHours

MAX_PHOTO_MB = 5


def check_image_size(image):
    if image and hasattr(image, "size") and image.size > MAX_PHOTO_MB * 1024 * 1024:
        raise forms.ValidationError(f"الصورة كبيرة، الحد {MAX_PHOTO_MB} ميقا.")
    return image


class StadiumForm(forms.ModelForm):
    class Meta:
        model = Stadium
        fields = (
            "name", "sport", "surface", "capacity", "city", "district", "address", "map_url",
            "price_per_hour", "slot_minutes", "description", "cover",
            "has_lighting", "has_parking", "has_changing_rooms", "has_showers", "has_water", "has_cafe",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "مثلاً: ملعب خماسي بعشب صناعي جديد، إضاءة قوية ومواقف قريبة."}),
            "cover": forms.FileInput(attrs={"accept": "image/*"}),
            "map_url": forms.URLInput(attrs={"dir": "ltr", "placeholder": "https://maps.google.com/..."}),
            "price_per_hour": forms.NumberInput(attrs={"dir": "ltr", "step": "5", "min": "10"}),
            "capacity": forms.NumberInput(attrs={"dir": "ltr", "min": "2", "max": "30"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        messages = {
            "name": "اكتب اسم الملعب.",
            "city": "اختر المدينة.",
            "district": "اكتب الحي.",
            "price_per_hour": "حدد سعر الساعة.",
        }
        for name, message in messages.items():
            self.fields[name].error_messages["required"] = message
        self.fields["city"].choices = [("", "اختر المدينة")] + [c for c in self.fields["city"].choices if c[0]]

    def clean_cover(self):
        return check_image_size(self.cleaned_data.get("cover"))


class WorkingHoursForm(forms.ModelForm):
    class Meta:
        model = WorkingHours
        fields = ("opens_at", "closes_at", "is_closed")
        widgets = {
            "opens_at": forms.TimeInput(attrs={"type": "time", "dir": "ltr"}, format="%H:%M"),
            "closes_at": forms.TimeInput(attrs={"type": "time", "dir": "ltr"}, format="%H:%M"),
        }


class BaseHoursFormSet(BaseModelFormSet):
    def clean(self):
        super().clean()
        if all(f.cleaned_data.get("is_closed") for f in self.forms if hasattr(f, "cleaned_data")):
            raise forms.ValidationError("لازم يكون الملعب فاتح يوم واحد على الأقل.")


WorkingHoursFormSet = modelformset_factory(
    WorkingHours, form=WorkingHoursForm, formset=BaseHoursFormSet, extra=0, can_delete=False,
)


class PhotoForm(forms.ModelForm):
    class Meta:
        model = StadiumPhoto
        fields = ("image", "caption")
        widgets = {"image": forms.FileInput(attrs={"accept": "image/*"})}
        labels = {"image": "صورة جديدة"}

    def clean_image(self):
        return check_image_size(self.cleaned_data.get("image"))


class StadiumFilterForm(forms.Form):
    SORTS = [
        ("recommended", "الأحدث"),
        ("price", "الأرخص"),
        ("-price", "الأغلى"),
        ("name", "الاسم"),
    ]
    q = forms.CharField(required=False, label="ابحث", widget=forms.TextInput(attrs={"placeholder": "اسم الملعب أو الحي", "type": "search"}))
    city = forms.ChoiceField(required=False, label="المدينة", choices=[("", "كل المدن")] + [(c, c) for c in SAUDI_CITIES])
    sport = forms.ChoiceField(required=False, label="الرياضة", choices=[("", "كل الرياضات")] + list(Sport.choices))
    surface = forms.ChoiceField(required=False, label="الأرضية", choices=[("", "أي أرضية")] + list(Surface.choices))
    max_price = forms.IntegerField(required=False, min_value=0, label="أعلى سعر للساعة", widget=forms.NumberInput(attrs={"placeholder": "مثلاً 300", "dir": "ltr", "step": "10"}))
    date = forms.DateField(required=False, label="فاضي بتاريخ", widget=forms.DateInput(attrs={"type": "date", "dir": "ltr"}))
    lighting = forms.BooleanField(required=False, label="فيه إضاءة")
    parking = forms.BooleanField(required=False, label="فيه مواقف")
    sort = forms.ChoiceField(required=False, label="الترتيب", choices=SORTS)

    def active_count(self):
        if not self.is_valid():
            return 0
        return sum(1 for k, v in self.cleaned_data.items() if k != "sort" and v not in (None, "", False))
