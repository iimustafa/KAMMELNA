from django import forms

from accounts.models import Profile


class NotificationPrefsForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("notify_email", "notify_sms")
