from django import forms
from django.utils import timezone

from stadiums.models import Stadium
from teams.forms import _image_ok

from .models import MAX_BRACKET, Tournament
from .rules import DEFAULT_RULES


class TournamentForm(forms.ModelForm):
    class Meta:
        model = Tournament
        fields = ("name", "sport", "city", "stadium", "size", "logo", "registration_opens", "registration_closes", "starts_on", "ends_on",
                  "min_teams", "max_teams", "min_players", "max_players", "requires_approval", "seeding", "entry_fee", "prize",
                  "description", "requirements", "rules")
        widgets = {
            "registration_opens": forms.DateInput(attrs={"type": "date"}),
            "registration_closes": forms.DateInput(attrs={"type": "date"}),
            "starts_on": forms.DateInput(attrs={"type": "date"}),
            "ends_on": forms.DateInput(attrs={"type": "date"}),
            "logo": forms.FileInput(attrs={"accept": "image/*"}),
            "min_teams": forms.NumberInput(attrs={"min": 2, "max": MAX_BRACKET}),
            "max_teams": forms.NumberInput(attrs={"min": 2, "max": MAX_BRACKET}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "requirements": forms.Textarea(attrs={"rows": 3}),
            "rules": forms.Textarea(attrs={"rows": 16}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stadium"].queryset = Stadium.objects.public().order_by("city", "name")
        self.fields["stadium"].required = False
        self.fields["stadium"].empty_label = "يتحدد لاحقًا"
        if not self.instance.pk:
            self.fields["rules"].initial = DEFAULT_RULES
        self.fields["rules"].help_text = "كتبنا لك شروط جاهزة، عدّل عليها براحتك. العنوان ينتهي بـ : وكل شرط في سطر يبدأ بـ -"
        self.fields["city"].choices = [("", "اختر المدينة")] + [c for c in self.fields["city"].choices if c[0]]
        if self.instance.pk and self.instance.status != Tournament.Status.DRAFT:
            # Once teams can register, the conditions they registered under don't change.
            for name in ("sport", "min_players", "max_players", "requires_approval"):
                self.fields[name].disabled = True
                self.fields[name].help_text = "ما يتغير بعد فتح التسجيل."

    def clean_logo(self):
        return _image_ok(self.cleaned_data.get("logo"))

    def clean(self):
        data = super().clean()
        today = timezone.localdate()
        opens, closes, starts, ends = (data.get(k) for k in ("registration_opens", "registration_closes", "starts_on", "ends_on"))
        if starts and starts < today and (not self.instance.pk or "starts_on" in self.changed_data):
            self.add_error("starts_on", "اختر تاريخ جاي.")
        if starts and closes and closes > starts:
            self.add_error("registration_closes", "التسجيل لازم يقفل قبل بداية البطولة أو بنفس اليوم.")
        if opens and closes and opens > closes:
            self.add_error("registration_opens", "بداية التسجيل لازم تكون قبل آخر يوم.")
        if ends and starts and ends < starts:
            self.add_error("ends_on", "النهاية بعد البداية.")
        low, high = data.get("min_teams"), data.get("max_teams")
        if low and high and low > high:
            self.add_error("min_teams", "أقل عدد فرق لازم يكون أقل من أو يساوي الأقصى.")
        if high and self.instance.pk:
            active = self.instance.active_entries().count()
            if high < active:
                self.add_error("max_teams", f"فيه {active} فرق مسجلة، ما تقدر تنزل الحد تحتهم.")
        low_p, high_p = data.get("min_players"), data.get("max_players")
        if low_p and high_p and high_p < low_p:
            self.add_error("max_players", "الأقصى لازم يكون أكبر من أو يساوي الأقل.")
        return data


class CancelForm(forms.Form):
    reason = forms.CharField(label="سبب الإلغاء", max_length=250)
