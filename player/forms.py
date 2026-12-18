from django import forms

from accounts.models import Profile


class NotificationPrefsForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("notify_email", "notify_sms")

    # The model's labels talk about bookings, which organizers and providers don't make.
    LABELS = {
        "organizer": ("وصلني تحديثات بطولاتي وطاقمها والتحديثات المهمة على الإيميل",
                      "وصلني تحديثات بطولاتي وطاقمها برسالة نصية على جوالي"),
        "provider": ("وصلني الطلبات الجديدة على خدماتي وحالة حجوزاتها على الإيميل",
                     "وصلني الطلبات الجديدة على خدماتي برسالة نصية على جوالي"),
    }

    def __init__(self, *args, role="", **kwargs):
        super().__init__(*args, **kwargs)
        if role in self.LABELS:
            self.fields["notify_email"].label, self.fields["notify_sms"].label = self.LABELS[role]


class PassportPrivacyForm(forms.ModelForm):
    """Who sees the player passport, and which parts of it. Scouts have their own settings page."""

    class Meta:
        model = Profile
        fields = ("passport_visibility", "show_stats", "show_history", "show_achievements", "show_teams")
        widgets = {"passport_visibility": forms.RadioSelect}

    def __init__(self, *args, minor=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.minor = minor
        if minor:
            self.fields["passport_visibility"].help_text = "عمرك أقل من ١٨، فجوازك ما يظهر إلا للمسجّلين في تقسيمة حتى لو اخترت «أي أحد»."
