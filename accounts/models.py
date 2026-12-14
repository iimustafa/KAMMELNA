from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.urls import reverse


phone_validator = RegexValidator(
    regex=r"^\+?\d{9,15}$",
    message="رقم الجوال يجب أن يتكون من 9 إلى 15 رقمًا، ويمكن أن يبدأ بـ +.",
)


class User(AbstractUser):
    class Role(models.TextChoices):
        PLAYER = "player", "لاعب"
        STADIUM_OWNER = "stadium_owner", "مالك ملعب"
        ORGANIZER = "organizer", "منظم بطولات"
        PROVIDER = "provider", "مقدم خدمة رياضية"

    email = models.EmailField("البريد الإلكتروني", unique=True)
    role = models.CharField("نوع الحساب", max_length=20, choices=Role.choices, default=Role.PLAYER)
    phone = models.CharField("رقم الجوال", max_length=16, blank=True, validators=[phone_validator])

    class Meta:
        verbose_name = "مستخدم"
        verbose_name_plural = "المستخدمون"

    def __str__(self):
        return self.get_full_name() or self.username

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
    def initials(self):
        parts = [self.first_name, self.last_name] if self.first_name else [self.username]
        return "".join(p[0] for p in parts if p)[:2].upper()


class Profile(models.Model):
    class Position(models.TextChoices):
        GOALKEEPER = "gk", "حارس مرمى"
        DEFENDER = "def", "مدافع"
        MIDFIELDER = "mid", "لاعب وسط"
        FORWARD = "fwd", "مهاجم"

    class Foot(models.TextChoices):
        RIGHT = "right", "اليمنى"
        LEFT = "left", "اليسرى"
        BOTH = "both", "الاثنتان"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    avatar = models.ImageField("الصورة الشخصية", upload_to="avatars/", blank=True)
    bio = models.TextField("نبذة", max_length=500, blank=True)
    city = models.CharField("المدينة", max_length=60, blank=True)
    date_of_birth = models.DateField("تاريخ الميلاد", null=True, blank=True)
    position = models.CharField("المركز", max_length=3, choices=Position.choices, blank=True)
    preferred_foot = models.CharField("القدم المفضلة", max_length=5, choices=Foot.choices, blank=True)
    skill_level = models.PositiveSmallIntegerField(
        "المستوى",
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="من 1 (مبتدئ) إلى 5 (محترف)",
    )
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
        fields = [self.avatar, self.bio, self.city, self.date_of_birth, self.position, self.preferred_foot]
        return round(100 * sum(1 for f in fields if f) / len(fields))
