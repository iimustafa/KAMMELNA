from datetime import datetime, time, timedelta

from django import forms
from django.forms import BaseModelFormSet, modelformset_factory

from accounts.models import SAUDI_CITIES

from .models import Closure, PitchSize, Stadium, StadiumPhoto, Surface, WorkingHours

MAX_PHOTO_MB = 5


def check_image_size(image):
    if image and hasattr(image, "size") and image.size > MAX_PHOTO_MB * 1024 * 1024:
        raise forms.ValidationError(f"الصورة كبيرة، الحد {MAX_PHOTO_MB} ميقا.")
    return image


class StadiumForm(forms.ModelForm):
    class Meta:
        model = Stadium
        fields = (
            "name", "size", "surface", "city", "district", "address", "map_url",
            "price_per_hour", "slot_minutes", "description", "cover",
            "has_lighting", "has_parking", "has_changing_rooms", "has_showers", "has_water", "has_cafe",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "مثلاً: ملعب خماسي بعشب صناعي جديد، إضاءة قوية ومواقف قريبة."}),
            "cover": forms.FileInput(attrs={"accept": "image/*"}),
            "map_url": forms.URLInput(attrs={"dir": "ltr", "placeholder": "https://maps.google.com/..."}),
            "price_per_hour": forms.NumberInput(attrs={"dir": "ltr", "step": "5", "min": "10"}),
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
    size = forms.ChoiceField(required=False, label="نوع الملعب", choices=[("", "كل الأنواع")] + list(PitchSize.choices))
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


class PricingForm(forms.ModelForm):
    """Prices and booking rules, on the owner's pricing & availability page."""

    class Meta:
        model = Stadium
        fields = (
            "price_per_hour", "peak_price_per_hour", "peak_starts_at", "weekend_price_per_hour",
            "slot_minutes", "min_slots", "cancel_hours", "requires_approval",
        )
        widgets = {
            "price_per_hour": forms.NumberInput(attrs={"dir": "ltr", "step": "5", "min": "10"}),
            "peak_price_per_hour": forms.NumberInput(attrs={"dir": "ltr", "step": "5", "min": "10", "placeholder": "نفس السعر"}),
            "weekend_price_per_hour": forms.NumberInput(attrs={"dir": "ltr", "step": "5", "min": "10", "placeholder": "نفس السعر"}),
            "peak_starts_at": forms.TimeInput(attrs={"type": "time", "dir": "ltr"}, format="%H:%M"),
            "cancel_hours": forms.NumberInput(attrs={"dir": "ltr", "min": "0", "max": "72"}),
        }

    def clean(self):
        data = super().clean()
        if bool(data.get("peak_price_per_hour")) != bool(data.get("peak_starts_at")):
            raise forms.ValidationError("سعر الذروة يحتاج سعر ووقت بداية مع بعض، أو خلهم فاضيين.")
        return data


class ClosureForm(forms.Form):
    """Close the stadium for whole days (holiday) or block hours of one day (maintenance, private event)."""

    kind = forms.ChoiceField(label="السبب", choices=Closure.Kind.choices)
    first_day = forms.DateField(label="من يوم", widget=forms.DateInput(attrs={"type": "date", "dir": "ltr"}))
    last_day = forms.DateField(
        label="إلى يوم", required=False, help_text="للإجازة أكثر من يوم.",
        widget=forms.DateInput(attrs={"type": "date", "dir": "ltr"}),
    )
    all_day = forms.BooleanField(label="اليوم كامل", required=False, initial=True)
    from_time = forms.TimeField(label="من الساعة", required=False, widget=forms.TimeInput(attrs={"type": "time", "dir": "ltr"}))
    to_time = forms.TimeField(label="إلى الساعة", required=False, widget=forms.TimeInput(attrs={"type": "time", "dir": "ltr"}))
    note = forms.CharField(label="ملاحظة", required=False, max_length=150, widget=forms.TextInput(attrs={"placeholder": "مثلاً: تغيير العشب"}))

    def __init__(self, *args, stadium, **kwargs):
        self.stadium = stadium
        super().__init__(*args, **kwargs)

    def clean(self):
        from django.utils import timezone

        data = super().clean()
        first, last = data.get("first_day"), data.get("last_day") or data.get("first_day")
        if not first:
            return data
        if last < first:
            raise forms.ValidationError("آخر يوم قبل أول يوم.")
        if (last - first).days > 60:
            raise forms.ValidationError("أطول إغلاق ٦٠ يوم. للإيقاف الأطول استخدم «وقّف الحجز» من ملاعبي.")
        if data.get("all_day"):
            start = timezone.make_aware(datetime.combine(first, time.min))
            end = timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min))
            window = self.stadium.opening_window(last)
            if window and window[1] > end:  # the last day's after-midnight hours belong to it too
                end = window[1]
        else:
            if data.get("last_day") and last != first:
                raise forms.ValidationError("حجب ساعات يكون ليوم واحد. للأيام الكاملة اختر «اليوم كامل».")
            if not (data.get("from_time") and data.get("to_time")):
                raise forms.ValidationError("حدد من الساعة وإلى الساعة.")
            start = timezone.make_aware(datetime.combine(first, data["from_time"]))
            end = timezone.make_aware(datetime.combine(first, data["to_time"]))
            if end <= start:
                end += timedelta(days=1)
        if end <= timezone.now():
            raise forms.ValidationError("هالوقت فات.")
        clash = self.stadium.bookings.active().filter(start__lt=end, end__gt=start).order_by("start").first()
        if clash:
            raise forms.ValidationError(
                f"فيه حجز في هالوقت ({clash.reference}، {timezone.localtime(clash.start):%Y-%m-%d %H:%M}). ألغه أول أو اختر وقت ثاني."
            )
        data["start"], data["end"] = start, end
        return data

    def save(self):
        return Closure.objects.create(
            stadium=self.stadium, kind=self.cleaned_data["kind"], start=self.cleaned_data["start"],
            end=self.cleaned_data["end"], note=self.cleaned_data["note"],
        )
