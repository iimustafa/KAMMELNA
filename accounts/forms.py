from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import Profile, User


class SignUpForm(UserCreationForm):
    first_name = forms.CharField(label="الاسم الأول", max_length=150)
    last_name = forms.CharField(label="اسم العائلة", max_length=150)
    email = forms.EmailField(label="البريد الإلكتروني")
    role = forms.ChoiceField(
        label="نوع الحساب",
        choices=User.Role.choices,
        initial=User.Role.PLAYER,
        widget=forms.RadioSelect,
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("first_name", "last_name", "username", "email", "phone", "role")
        labels = {"username": "اسم المستخدم"}

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("هذا البريد مسجل مسبقًا.")
        return email


class LoginForm(AuthenticationForm):
    username = forms.CharField(label="اسم المستخدم أو البريد", widget=forms.TextInput(attrs={"autofocus": True}))


class UserUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("هذا البريد مسجل مسبقًا.")
        return email


class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("avatar", "city", "date_of_birth", "position", "preferred_foot", "skill_level", "bio")
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "skill_level": forms.NumberInput(attrs={"type": "range", "min": 1, "max": 5}),
            "bio": forms.Textarea(attrs={"rows": 4}),
        }
