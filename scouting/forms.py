from django import forms
from django.utils import timezone

from accounts.models import SAUDI_CITIES

from .models import AGE_GROUPS, POSITIONS, PlayerPrivacy, ScoutingNote, ScoutProfile, ScoutRequest, WatchEntry
from .selectors import SORTS

PRIVACY_FIELDS = ("discoverable", "show_passport", "show_stats", "share_matches", "share_sessions", "share_venue",
                  "accept_contact", "accept_trials")
PRIVACY_HELP = {
    "discoverable": "لو قفلته، ما يلقاك أي كشّاف في البحث ولا يقدر يفتح صفحتك أو يتابعك. متاح لمن عمره ١٨ وفوق.",
    "show_passport": "جوازك العام: المباريات اللي لعبتها، الشارات، وأفضل لاعب.",
    "show_stats": "عدد المباريات، متوسط تقييم اللاعبين لك، أفضل لاعب ونسبة الحضور.",
    "share_matches": "الكشّاف اللي حاطك في قائمته يشوف مبارياتك الجاية (اليوم والوقت) ويوصله تنبيه لما تنضم لمباراة.",
    "share_sessions": "نفس الشي لحجوزات الملاعب المؤكدة حقتك. الحجوزات المعلقة والملغية ما تنشارك أبد.",
    "share_venue": "بدونه يشوف الكشّاف اليوم والوقت بس، بدون اسم الملعب ولا مكانه.",
    "accept_contact": "الكشّاف يرسل لك رسالة داخل تقسيمة. رقمك وإيميلك ما يوصلونه أبد.",
    "accept_trials": "دعوات لتجارب أداء في أندية وأكاديميات. أنت اللي تقبل أو ترفض.",
}


class PrivacyForm(forms.ModelForm):
    class Meta:
        model = PlayerPrivacy
        fields = PRIVACY_FIELDS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, help_text in PRIVACY_HELP.items():
            self.fields[name].help_text = help_text


class ScoutProfileForm(forms.ModelForm):
    positions = forms.MultipleChoiceField(label="المراكز اللي تدوّرها", choices=POSITIONS, required=False,
                                          widget=forms.CheckboxSelectMultiple)
    age_groups = forms.MultipleChoiceField(label="الفئات العمرية", choices=AGE_GROUPS, required=False,
                                           widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = ScoutProfile
        fields = ("display_name", "organization", "academy", "city", "country", "positions", "age_groups",
                  "experience", "bio", "notify_activities", "notify_reminders", "notify_sms")
        widgets = {"experience": forms.Textarea(attrs={"rows": 3}), "bio": forms.Textarea(attrs={"rows": 3})}


class DiscoverForm(forms.Form):
    q = forms.CharField(label="الاسم", required=False, max_length=60)
    city = forms.ChoiceField(label="المدينة", required=False, choices=[("", "كل المدن")] + [(c, c) for c in SAUDI_CITIES])
    position = forms.ChoiceField(label="المركز", required=False, choices=[("", "كل المراكز")] + list(POSITIONS))
    age_group = forms.ChoiceField(label="العمر", required=False, choices=[("", "كل الأعمار")] + AGE_GROUPS)
    rating_min = forms.DecimalField(label="أقل تقييم", required=False, min_value=1, max_value=5, decimal_places=1)
    rating_max = forms.DecimalField(label="أعلى تقييم", required=False, min_value=1, max_value=5, decimal_places=1)
    played_min = forms.IntegerField(label="أقل عدد مباريات", required=False, min_value=0, max_value=500)
    active = forms.BooleanField(label="لعب آخر ٣٠ يوم", required=False)
    has_upcoming = forms.BooleanField(label="عنده نشاط جاي يشاركه", required=False)
    sort = forms.ChoiceField(label="الترتيب", required=False, choices=[(k, v[1]) for k, v in SORTS.items()])


class NoteForm(forms.ModelForm):
    class Meta:
        model = ScoutingNote
        fields = ("title", "technical", "tactical", "physical", "strengths", "improvements", "assessment", "priority")
        widgets = {
            "technical": forms.Select(choices=[("", "—")] + [(i, i) for i in range(1, 6)]),
            "tactical": forms.Select(choices=[("", "—")] + [(i, i) for i in range(1, 6)]),
            "physical": forms.Select(choices=[("", "—")] + [(i, i) for i in range(1, 6)]),
            "strengths": forms.Textarea(attrs={"rows": 2}), "improvements": forms.Textarea(attrs={"rows": 2}),
            "assessment": forms.Textarea(attrs={"rows": 3}),
        }


class ContactForm(forms.ModelForm):
    class Meta:
        model = ScoutRequest
        fields = ("organization", "reason", "message", "scout_contact")
        widgets = {"message": forms.Textarea(attrs={"rows": 4})}


class TrialForm(forms.ModelForm):
    proposed_at = forms.DateTimeField(label="الموعد المقترح", required=False,
                                      widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
                                      input_formats=["%Y-%m-%dT%H:%M"])

    class Meta:
        model = ScoutRequest
        fields = ("trial_type", "title", "organization", "proposed_at", "venue", "message", "instructions", "scout_contact")
        widgets = {"message": forms.Textarea(attrs={"rows": 4}), "instructions": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trial_type"].required = True
        self.fields["title"].required = True

    def clean_proposed_at(self):
        value = self.cleaned_data.get("proposed_at")
        if value and value <= timezone.now():
            raise forms.ValidationError("الموعد لازم يكون بعد الحين.")
        return value


class EntryForm(forms.ModelForm):
    class Meta:
        model = WatchEntry
        fields = ("priority", "notes", "notify")
