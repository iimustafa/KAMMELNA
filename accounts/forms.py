from datetime import date

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, SetPasswordForm, UserCreationForm
from django.core.validators import RegexValidator
from django.urls import reverse

from .models import COUNTRY_CODE, Profile, User, normalize_phone, phone_validator

ARABIC_MONTHS = {
    1: "يناير", 2: "فبراير", 3: "مارس", 4: "أبريل", 5: "مايو", 6: "يونيو",
    7: "يوليو", 8: "أغسطس", 9: "سبتمبر", 10: "أكتوبر", 11: "نوفمبر", 12: "ديسمبر",
}


class PhoneInput(forms.TextInput):
    def __init__(self, attrs=None):
        super().__init__({
            "inputmode": "tel", "autocomplete": "tel-national", "dir": "ltr", "placeholder": "5XXXXXXXX", **(attrs or {}),
        })

    def format_value(self, value):
        value = super().format_value(value) or ""
        return value[len(COUNTRY_CODE):] if value.startswith(COUNTRY_CODE) else value


class PhoneField(forms.CharField):
    widget = PhoneInput

    def __init__(self, **kwargs):
        kwargs.setdefault("label", "رقم جوالك")
        kwargs.setdefault("max_length", 20)
        kwargs.setdefault("error_messages", {"required": "لازم تكتب رقم جوالك."})
        super().__init__(**kwargs)

    def clean(self, value):
        value = normalize_phone(super().clean(value))
        if value:
            phone_validator(value)
        return value


class BirthDateWidget(forms.SelectDateWidget):
    is_date_select = True

    def __init__(self):
        this_year = date.today().year
        super().__init__(
            years=range(this_year - 6, this_year - 81, -1),
            months=ARABIC_MONTHS,
            empty_label=("السنة", "الشهر", "اليوم"),
        )


PASSWORD_HELP = "٨ حروف على الأقل، ولا تكون أرقام بس أو قريبة من اسمك أو رقمك."


def with_placeholder(field, text):
    field.choices = [("", text)] + [c for c in field.choices if c[0] != ""]


class SignUpForm(UserCreationForm):
    first_name = forms.CharField(label="اسمك", max_length=150, error_messages={"required": "اكتب اسمك."})
    last_name = forms.CharField(label="اسم العايلة", max_length=150, error_messages={"required": "اكتب اسم العايلة."})
    phone = PhoneField()
    email = forms.EmailField(
        label="إيميلك",
        error_messages={"required": "اكتب إيميلك.", "invalid": "الإيميل مكتوب غلط."},
        widget=forms.EmailInput(attrs={"dir": "ltr", "autocomplete": "email"}),
    )
    role = forms.ChoiceField(
        label="وش تبي تكون؟",
        choices=User.Role.choices,
        initial=User.Role.PLAYER,
        widget=forms.RadioSelect,
        error_messages={"required": "اختر وش تبي تكون.", "invalid_choice": "اختر من الخيارات."},
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("first_name", "last_name", "phone", "email", "role")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "كلمة السر"
        self.fields["password1"].help_text = PASSWORD_HELP
        self.fields["password2"].label = "أكّد كلمة السر"
        self.fields["password2"].help_text = ""
        self.fields["password1"].error_messages["required"] = "اكتب كلمة السر."
        self.fields["password2"].error_messages["required"] = "أكّد كلمة السر."
        self.fields.pop("usable_password", None)
        self.error_messages["password_mismatch"] = "كلمتين السر مو نفس بعض."

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if User.objects.filter(phone=phone).exists():
            raise forms.ValidationError("هالرقم مسجّل قبل، جرّب تسجّل دخول.")
        return phone

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("هالإيميل مسجّل قبل.")
        return email


class LoginForm(AuthenticationForm):
    """Sign in with a Saudi mobile number or an email: the player picks which one."""

    METHODS = [("phone", "رقم الجوال"), ("email", "الإيميل")]

    method = forms.ChoiceField(label="وش تبي تدخل فيه؟", choices=METHODS, initial="phone", widget=forms.RadioSelect, required=False)
    phone = forms.CharField(label="رقم جوالك", max_length=20, required=False, widget=PhoneInput(attrs={"autocomplete": "tel-national"}))
    email = forms.CharField(
        label="إيميلك", max_length=254, required=False,
        widget=forms.EmailInput(attrs={"dir": "ltr", "autocomplete": "email", "placeholder": "name@example.com"}),
    )
    password = forms.CharField(
        label="كلمة السر", strip=False, error_messages={"required": "اكتب كلمة السر."},
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    field_order = ["method", "phone", "email", "password"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["username"]
        self.error_messages["invalid_login"] = "البيانات غلط، تأكد من {what} وكلمة السر وجرّب مرة ثانية."
        self.error_messages["inactive"] = "هالحساب موقوف. تواصل معنا."

    @property
    def chosen_method(self):
        value = (self.data.get(self.add_prefix("method")) if self.is_bound else None) or self.initial.get("method") or "phone"
        return value if value in dict(self.METHODS) else "phone"

    def clean(self):
        method = self.cleaned_data.get("method") or "phone"
        password = self.cleaned_data.get("password")
        identifier = ""
        if method == "email":
            identifier = (self.cleaned_data.get("email") or "").strip().lower()
            if not identifier:
                self.add_error("email", "اكتب إيميلك.")
            elif "@" not in identifier:
                self.add_error("email", "الإيميل مكتوب غلط.")
                identifier = ""
        else:
            raw = self.cleaned_data.get("phone") or ""
            identifier = normalize_phone(raw)
            if not raw.strip():
                self.add_error("phone", "اكتب رقم جوالك.")
            else:
                try:
                    phone_validator(identifier)
                except forms.ValidationError as error:
                    self.add_error("phone", error)
                    identifier = ""
        if identifier and password:
            self.user_cache = authenticate(self.request, username=identifier, password=password)
            if self.user_cache is None:
                what = "الإيميل" if method == "email" else "الرقم"
                raise forms.ValidationError(self.error_messages["invalid_login"].format(what=what), code="invalid_login")
            self.confirm_login_allowed(self.user_cache)
        return self.cleaned_data


USERNAME_HELP = "حروف إنجليزية صغيرة وأرقام و _ بس، من ٣ إلى ٢٠ حرف. يطلع في رابط جوازك."


class UserUpdateForm(forms.ModelForm):
    phone = PhoneField()
    username = forms.CharField(
        label="اسم المستخدم", min_length=3, max_length=20, help_text=USERNAME_HELP,
        widget=forms.TextInput(attrs={"dir": "ltr", "autocomplete": "username"}),
        validators=[RegexValidator(r"^[a-z0-9_]+$", "استخدم حروف إنجليزية صغيرة وأرقام و _ بس.")],
        error_messages={"required": "اكتب اسم مستخدم.", "min_length": "اسم المستخدم ٣ حروف على الأقل."},
    )

    class Meta:
        model = User
        fields = ("first_name", "last_name", "username", "email", "phone")
        labels = {"first_name": "اسمك", "last_name": "اسم العايلة", "email": "إيميلك"}
        widgets = {"email": forms.EmailInput(attrs={"dir": "ltr"})}

    def __init__(self, *args, with_username=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        if not with_username:
            del self.fields["username"]

    def clean_username(self):
        username = self.cleaned_data["username"].strip().lower()
        if User.objects.filter(username__iexact=username).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("اسم المستخدم مأخوذ، جرّب غيره.")
        return username

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if User.objects.filter(phone=phone).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("هالرقم مسجّل باسم واحد ثاني.")
        return phone

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("هالإيميل مسجّل باسم واحد ثاني.")
        return email


class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("avatar", "city", "date_of_birth", "position", "preferred_foot", "skill_level", "bio")
        labels = {
            "avatar": "صورتك",
            "city": "وش مدينتك؟",
            "date_of_birth": "متى ميلادك؟",
            "position": "وش مركزك؟",
            "preferred_foot": "وش رجلك القوية؟",
            "skill_level": "مستواك",
            "bio": "كلمتين عنك",
        }
        widgets = {
            "avatar": forms.FileInput(attrs={"accept": "image/*"}),
            "date_of_birth": BirthDateWidget(),
            "skill_level": forms.NumberInput(attrs={"type": "range", "min": 1, "max": 5}),
            "bio": forms.Textarea(attrs={"rows": 4, "placeholder": "مثلاً: ألعب وسط، وأحب الخماسي كل خميس."}),
        }

    PLAYER_FIELDS = ("date_of_birth", "position", "preferred_foot", "skill_level")

    BIO = {
        "organizer": ("نبذة عنك كمنظم بطولات",
                      "مثلاً: أنظم بطولات خماسي في الرياض من ٢٠٢٢، نظمت ٦ بطولات وأهتم بالتحكيم والتنظيم والجوائز."),
        "provider": ("نبذة عنك وعن خدماتك",
                     "مثلاً: مصور مباريات في جدة من ٥ سنين، أصور الدوريات الشعبية وأسلّم الصور خلال يومين."),
    }

    def __init__(self, *args, player=True, role="", **kwargs):
        super().__init__(*args, **kwargs)
        if not player:
            # A stadium owner's or organizer's account isn't a player passport: no position, foot or level.
            for name in self.PLAYER_FIELDS:
                del self.fields[name]
            self.fields["bio"].label = "نبذة عنك وعن ملاعبك"
            self.fields["bio"].widget.attrs["placeholder"] = "مثلاً: عندي ملعبين خماسي في الرياض، مفتوحة كل يوم من العصر."
            if role in self.BIO:
                self.fields["bio"].label, self.fields["bio"].widget.attrs["placeholder"] = self.BIO[role]
        required = {
            "city": "اختر مدينتك.",
            "date_of_birth": "اختر تاريخ ميلادك.",
            "position": "اختر مركزك.",
            "preferred_foot": "اختر رجلك القوية.",
            "skill_level": "حدد مستواك.",
            "bio": "اكتب كلمتين عنك.",
        }
        for name, message in required.items():
            if name not in self.fields:
                continue
            self.fields[name].required = True
            self.fields[name].error_messages["required"] = message
        with_placeholder(self.fields["city"], "اختر مدينتك")
        if player:
            self.fields["date_of_birth"].error_messages["invalid"] = "التاريخ غلط، تأكد من اليوم والشهر."
            with_placeholder(self.fields["position"], "اختر مركزك")
            with_placeholder(self.fields["preferred_foot"], "اختر")


# ---- Forgotten password ----

def _reset_minutes():
    from django.conf import settings

    return settings.PASSWORD_RESET_TIMEOUT // 60


class ResetRequestForm(PasswordResetForm):
    """Ask for the account's email and send a one-time reset link, in the site's Arabic email style.

    Like Django's form, it never says whether the email has an account, so nobody can use it to find users.
    """

    email = forms.EmailField(
        label="إيميلك", max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "dir": "ltr", "placeholder": "name@example.com"}),
        error_messages={"required": "اكتب إيميلك.", "invalid": "اكتب إيميل صحيح، مثل name@example.com"},
    )

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email, html_email_template_name=None):
        from notifications.services import send_email

        user = context["user"]
        link = reverse("accounts:password_reset_confirm", kwargs={"uidb64": context["uid"], "token": context["token"]})
        send_email(user, "رابط تغيير كلمة السر", [
            "وصلنا طلب لتغيير كلمة السر حقت حسابك في تقسيمة.",
            "اضغط الزر تحت واختر كلمة سر جديدة.",
            f"الرابط يشتغل مرة وحدة بس، وينتهي بعد {_reset_minutes()} دقيقة.",
            "ما طلبت هالشي؟ تجاهل الإيميل، وكلمة السر حقتك ما بتتغير.",
        ], link, "غيّر كلمة السر", always=True)


class NewPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "كلمة السر الجديدة"
        self.fields["new_password1"].help_text = PASSWORD_HELP
        self.fields["new_password2"].label = "أكّد كلمة السر الجديدة"
        self.fields["new_password2"].help_text = ""
        self.fields["new_password1"].error_messages["required"] = "اكتب كلمة السر الجديدة."
        self.fields["new_password2"].error_messages["required"] = "أكّد كلمة السر الجديدة."
        self.error_messages["password_mismatch"] = "كلمتين السر مو نفس بعض."

    def save(self, commit=True):
        from notifications.services import send_email

        user = super().save(commit)
        if commit:
            # Tell the owner, in case it wasn't them.
            send_email(user, "تغيّرت كلمة السر", [
                "تم تغيير كلمة السر حقت حسابك في تقسيمة.",
                "لو أنت اللي غيّرتها فما عليك شي.",
                "ما غيّرتها أنت؟ غيّرها الحين من «نسيت كلمة السر» وتواصل معنا.",
            ], reverse("accounts:login"), "سجّل دخول", always=True)
        return user
