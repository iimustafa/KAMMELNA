import re
import secrets

from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.urls import reverse

COUNTRY_CODE = "+966"

phone_validator = RegexValidator(
    regex=r"^\+9665\d{8}$",
    message="الرقم غلط، اكتبه يبدأ بـ 5 مثل 5XXXXXXXX.",
)


def normalize_phone(value):
    """Return a Saudi mobile number as +9665XXXXXXXX, accepting 05…, 5…, 966…, 00966… and Arabic digits."""
    if not value:
        return ""
    digits = re.sub(r"\D", "", value.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
    for prefix in ("00966", "966"):
        if digits.startswith(prefix):
            digits = digits[len(prefix):]
            break
    if len(digits) == 10 and digits.startswith("05"):
        digits = digits[1:]
    return COUNTRY_CODE + digits if len(digits) == 9 and digits.startswith("5") else digits


def generate_username():
    while True:
        username = f"k{secrets.token_hex(4)}"
        if not User.objects.filter(username=username).exists():
            return username


class User(AbstractUser):
    class Role(models.TextChoices):
        PLAYER = "player", "لاعب"
        STADIUM_OWNER = "stadium_owner", "مالك ملعب"
        ORGANIZER = "organizer", "منظم بطولات"
        PROVIDER = "provider", "مقدم خدمة رياضية"
        SCOUT = "scout", "كشّاف مواهب"

    email = models.EmailField("البريد الإلكتروني", unique=True)
    role = models.CharField("وش تبي تكون؟", max_length=20, choices=Role.choices, default=Role.PLAYER)
    phone = models.CharField(
        "رقم الجوال", max_length=13, unique=True, null=True, blank=True, validators=[phone_validator],
        error_messages={"unique": "هالرقم مسجّل قبل."},
    )

    class Meta:
        verbose_name = "مستخدم"
        verbose_name_plural = "المستخدمون"

    def __str__(self):
        return self.get_full_name() or self.username

    def save(self, *args, **kwargs):
        self.phone = normalize_phone(self.phone) or None
        if not self.username:
            self.username = generate_username()
        super().save(*args, **kwargs)

    def has_role(self, *roles):
        return self.is_superuser or self.is_staff or self.role in roles

    @property
    def is_player(self):
        return self.role == self.Role.PLAYER

    @property
    def is_stadium_owner(self):
        return self.role == self.Role.STADIUM_OWNER

    @property
    def is_organizer(self):
        return self.role == self.Role.ORGANIZER

    @property
    def is_provider(self):
        return self.role == self.Role.PROVIDER

    @property
    def is_scout(self):
        return self.role == self.Role.SCOUT

    @property
    def has_own_desk(self):
        """Organizers and service providers get their own dashboard instead of the player's pages."""
        return self.role in (self.Role.ORGANIZER, self.Role.PROVIDER)

    @property
    def home_url(self):
        """Where this account lands after login or signup: owners run their stadiums, scouts scout, everyone else plays."""
        if self.is_stadium_owner:
            return reverse("owner:overview")
        if self.is_scout:
            return reverse("scouting:dashboard")
        return reverse("player:home")

    @property
    def initials(self):
        parts = [self.first_name, self.last_name] if self.first_name else ["ك"]
        return "".join(p[0] for p in parts if p)[:2].upper()


SAUDI_CITIES = [
    "الرياض", "جدة", "مكة المكرمة", "المدينة المنورة", "الدمام", "الخبر", "الظهران", "الأحساء",
    "القطيف", "الجبيل", "الطائف", "تبوك", "بريدة", "عنيزة", "الرس", "حائل", "أبها", "خميس مشيط",
    "جازان", "نجران", "الباحة", "ينبع", "رابغ", "القنفذة", "بيشة", "عرعر", "سكاكا", "القريات",
    "حفر الباطن", "الخرج", "المجمعة", "الزلفي", "الدوادمي", "وادي الدواسر", "شرورة", "الوجه", "العلا",
]


class Profile(models.Model):
    class Position(models.TextChoices):
        GOALKEEPER = "gk", "حارس مرمى"
        DEFENDER = "def", "مدافع"
        MIDFIELDER = "mid", "لاعب وسط"
        FORWARD = "fwd", "مهاجم"

    class Foot(models.TextChoices):
        RIGHT = "right", "اليمين"
        LEFT = "left", "اليسار"
        BOTH = "both", "الثنتين"

    class Theme(models.TextChoices):
        DARK = "dark", "ليلي (الافتراضي)"
        LIGHT = "light", "نهاري"
        PITCH = "pitch", "أخضر الملعب"
        SAND = "sand", "رملي"
        SYSTEM = "system", "حسب جهازي"

    class Visibility(models.TextChoices):
        PUBLIC = "public", "أي أحد معه الرابط"
        MEMBERS = "members", "المسجّلين في تقسيمة بس"
        PRIVATE = "private", "أنا بس"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    avatar = models.ImageField("الصورة الشخصية", upload_to="avatars/", blank=True)
    bio = models.TextField("نبذة", max_length=500, blank=True)
    city = models.CharField("المدينة", max_length=60, blank=True, choices=[(c, c) for c in SAUDI_CITIES])
    date_of_birth = models.DateField("تاريخ الميلاد", null=True, blank=True)
    position = models.CharField("المركز", max_length=3, choices=Position.choices, blank=True)
    preferred_foot = models.CharField("القدم المفضلة", max_length=5, choices=Foot.choices, blank=True)
    skill_level = models.PositiveSmallIntegerField(
        "المستوى",
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="١ يعني مبتدئ، و٥ يعني محترف",
    )
    # Email notifications (stadium owners).
    notify_new_bookings = models.BooleanField("إيميل لما يوصلني حجز جديد", default=True)
    notify_cancellations = models.BooleanField("إيميل لما لاعب يلغي حجزه", default=True)
    # Booking status and other important updates (players).
    notify_email = models.BooleanField("وصلني حالة حجوزاتي والتحديثات المهمة على الإيميل", default=True)
    notify_sms = models.BooleanField("وصلني حالة حجوزاتي برسالة نصية على جوالي", default=True)
    # Who sees the player passport (/p/<username>/), and which parts of it. Scouts have their own settings
    # (scouting.PlayerPrivacy); a minor's passport is never public, whatever is chosen here.
    passport_visibility = models.CharField("مين يشوف جوازي", max_length=8, choices=Visibility.choices,
                                           default=Visibility.PUBLIC)
    show_stats = models.BooleanField("أظهر أرقامي وإحصائياتي", default=True)
    show_history = models.BooleanField("أظهر سجل مبارياتي ومسيرتي", default=True)
    show_achievements = models.BooleanField("أظهر إنجازاتي", default=True)
    show_teams = models.BooleanField("أظهر فرقي الحالية والسابقة", default=True)
    theme = models.CharField("مظهر الموقع", max_length=8, choices=Theme.choices, default=Theme.DARK)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ملف شخصي"
        verbose_name_plural = "الملفات الشخصية"

    def __str__(self):
        return f"ملف {self.user}"

    def get_absolute_url(self):
        return reverse("accounts:public_profile", args=[self.user.username])

    @property
    def completion(self):
        fields = [self.avatar, self.bio, self.city]
        if not self.user.is_stadium_owner and not self.user.has_own_desk:
            fields += [self.date_of_birth, self.position, self.preferred_foot]
        return round(100 * sum(1 for f in fields if f) / len(fields))
