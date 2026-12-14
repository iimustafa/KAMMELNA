from django import forms

from .models import Review

STARS = [(n, str(n)) for n in range(5, 0, -1)]


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ("overall", "cleanliness", "pitch", "facilities", "comment")
        widgets = {
            name: forms.RadioSelect(choices=STARS) for name in ("overall", "cleanliness", "pitch", "facilities")
        } | {"comment": forms.Textarea(attrs={"rows": 3, "placeholder": "وش عجبك؟ وش ودك يتحسن؟"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in Review.ASPECTS:
            self.fields[name].error_messages["required"] = "اختر عدد النجوم."
