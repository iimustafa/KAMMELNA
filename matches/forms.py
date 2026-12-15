from django import forms

from accounts.models import SAUDI_CITIES
from stadiums.models import PitchSize
from teams.models import Team

from .models import Level, Match


class MatchFilterForm(forms.Form):
    q = forms.CharField(label="الحي أو الملعب", required=False, widget=forms.TextInput(attrs={"placeholder": "مثلاً: النرجس"}))
    city = forms.ChoiceField(label="المدينة", required=False, choices=[("", "كل المدن")] + [(c, c) for c in SAUDI_CITIES])
    size = forms.ChoiceField(label="نوع الملعب", required=False, choices=[("", "كل الأنواع")] + list(PitchSize.choices))
    date = forms.DateField(label="التاريخ", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    after = forms.ChoiceField(label="من الساعة", required=False, choices=[("", "أي وقت")] + [(h, f"{h % 12 or 12}:00 {'ص' if h < 12 else 'م'}") for h in range(6, 24)])
    level = forms.ChoiceField(label="المستوى", required=False, choices=[("", "كل المستويات")] + [c for c in Level.choices if c[0] != "any"])
    spots = forms.IntegerField(label="أماكن فاضية على الأقل", required=False, min_value=1, max_value=20, widget=forms.NumberInput(attrs={"placeholder": "1"}))
    max_fee = forms.IntegerField(label="أعلى رسوم (ر.س)", required=False, min_value=0, widget=forms.NumberInput(attrs={"placeholder": "مثلاً 40"}))


class OpenMatchForm(forms.ModelForm):
    class Meta:
        model = Match
        fields = ("title", "level", "capacity", "fee", "team", "description")
        widgets = {"description": forms.Textarea(attrs={"rows": 3, "placeholder": "مثلاً: نجيب الكورة والأطقم، تعال قبل الموعد بربع ساعة."})}

    def __init__(self, *args, user=None, booking=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["team"].queryset = Team.objects.filter(memberships__player=user) if user else Team.objects.none()
        self.fields["team"].required = False
        self.fields["team"].label = "مباراة لفريقك؟ (لو تبي)"
        self.fields["team"].empty_label = "مباراة مفتوحة لأي لاعب"
        if booking is not None:
            players = booking.stadium.players
            self.fields["capacity"].initial = players
            self.fields["capacity"].help_text = f"الملعب {booking.stadium.get_size_display()} يكفي {players} لاعب."
            per_player = booking.total_price / players
            self.fields["fee"].initial = round(per_player)
            self.fields["fee"].help_text = f"سعر الحجز {booking.total_price:.0f} ر.س، يعني تقريبًا {per_player:.0f} ر.س للاعب."


class EditMatchForm(forms.ModelForm):
    class Meta:
        model = Match
        fields = ("title", "level", "capacity", "fee", "description")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class CancelMatchForm(forms.Form):
    reason = forms.CharField(
        label="ليش تلغيها؟ (لو تبي)", required=False, max_length=250,
        widget=forms.TextInput(attrs={"placeholder": "مثلاً: ما كمل العدد"}),
    )


class RatePlayerForm(forms.Form):
    player = forms.IntegerField(widget=forms.HiddenInput)
    score = forms.TypedChoiceField(label="تقييمك", coerce=int, choices=[(i, i) for i in range(5, 0, -1)], widget=forms.RadioSelect)
    comment = forms.CharField(label="تعليق (لو تبي)", required=False, max_length=300)


class BalanceForm(forms.Form):
    priority = forms.ChoiceField(label="الأولوية", choices=[("level", "توازن المستوى أول"), ("positions", "توزيع المراكز أول")], initial="level")
