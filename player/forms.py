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
