from datetime import timedelta

from django import forms
from django.utils import timezone

from accounts.models import Profile
from bookings.models import Review


class OwnerStadiumField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.name


class ReportFilterForm(forms.Form):
    first_day = forms.DateField(label="من", required=False, widget=forms.DateInput(attrs={"type": "date", "dir": "ltr"}))
    last_day = forms.DateField(label="إلى", required=False, widget=forms.DateInput(attrs={"type": "date", "dir": "ltr"}))
    stadium = OwnerStadiumField(label="الملعب", queryset=None, required=False, empty_label="كل ملاعبي")

    def __init__(self, *args, stadiums, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stadium"].queryset = stadiums

    def clean(self):
        data = super().clean()
        today = timezone.localdate()
        data["first_day"] = data.get("first_day") or today.replace(day=1)
        data["last_day"] = data.get("last_day") or today
        if data["last_day"] < data["first_day"]:
            raise forms.ValidationError("تاريخ «إلى» قبل «من».")
        if data["last_day"] - data["first_day"] > timedelta(days=366):
            raise forms.ValidationError("أطول فترة للتقرير سنة.")
        return data


class BookingFilterForm(forms.Form):
    q = forms.CharField(label="بحث", required=False, widget=forms.TextInput(attrs={"type": "search", "placeholder": "رقم الحجز، اسم أو جوال"}))
    stadium = OwnerStadiumField(label="الملعب", queryset=None, required=False, empty_label="كل ملاعبي")
    first_day = forms.DateField(label="من", required=False, widget=forms.DateInput(attrs={"type": "date", "dir": "ltr"}))
    last_day = forms.DateField(label="إلى", required=False, widget=forms.DateInput(attrs={"type": "date", "dir": "ltr"}))

    def __init__(self, *args, stadiums, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stadium"].queryset = stadiums


class ReplyForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ("reply",)
        widgets = {"reply": forms.Textarea(attrs={"rows": 3, "placeholder": "شكرًا على تقييمك…"})}
        labels = {"reply": "ردّك"}


class NotificationForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("notify_new_bookings", "notify_cancellations")
