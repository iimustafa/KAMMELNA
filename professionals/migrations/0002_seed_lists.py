"""Reference lists admins can edit later. get_or_create by slug: re-running never overwrites admin edits."""
from django.db import migrations

SPECIALTIES = [
    ("photo", "match", "تصوير مباريات"), ("photo", "action", "لقطات حركة"), ("photo", "portrait", "بورتريه لاعبين"),
    ("photo", "team", "صور فرق"), ("photo", "tournament", "تغطية بطولات"), ("photo", "video", "تصوير فيديو"),
    ("photo", "drone", "تصوير جوي (درون)"), ("photo", "editing", "تعديل وإخراج"),
    ("style", "energetic", "حماسي"), ("style", "analytical", "تحليلي"), ("style", "calm", "هادئ"),
    ("style", "storyteller", "قصصي"), ("style", "light", "خفيف وفكاهي"),
    ("role", "referee", "حكم ساحة"), ("role", "assistant", "حكم مساعد"), ("role", "fourth", "حكم رابع"),
    ("role", "var", "حكم فيديو"),
    ("referee", "offside", "التسلل"), ("referee", "fouls", "الأخطاء وسوء السلوك"), ("referee", "penalties", "ركلات الجزاء"),
    ("referee", "handball", "لمسة اليد"), ("referee", "positioning", "التمركز والحركة"),
]

CATEGORIES = [("matches", "مباريات"), ("tournaments", "بطولات"), ("portraits", "بورتريه"), ("teams", "فرق"),
              ("action", "حركة"), ("fans", "جماهير وأجواء")]

# The 17 Laws of the Game, by number and title only.
TOPICS = [
    ("law-01", "القانون 1: ميدان اللعب"), ("law-02", "القانون 2: الكرة"), ("law-03", "القانون 3: اللاعبون"),
    ("law-04", "القانون 4: مهمات اللاعبين"), ("law-05", "القانون 5: الحكم"), ("law-06", "القانون 6: الحكام الآخرون"),
    ("law-07", "القانون 7: مدة المباراة"), ("law-08", "القانون 8: بدء اللعب واستئنافه"),
    ("law-09", "القانون 9: الكرة في اللعب وخارج اللعب"), ("law-10", "القانون 10: تحديد نتيجة المباراة"),
    ("law-11", "القانون 11: التسلل"), ("law-12", "القانون 12: الأخطاء وسوء السلوك"), ("law-13", "القانون 13: الركلات الحرة"),
    ("law-14", "القانون 14: ركلة الجزاء"), ("law-15", "القانون 15: رمية التماس"), ("law-16", "القانون 16: ركلة المرمى"),
    ("law-17", "القانون 17: الركلة الركنية"),
]


def seed(apps, schema_editor):
    Specialty = apps.get_model("professionals", "Specialty")
    PortfolioCategory = apps.get_model("professionals", "PortfolioCategory")
    RefereeTopic = apps.get_model("professionals", "RefereeTopic")
    for order, (group, slug, name) in enumerate(SPECIALTIES):
        Specialty.objects.get_or_create(slug=f"{group}-{slug}", defaults={"group": group, "name": name, "order": order})
    for order, (slug, name) in enumerate(CATEGORIES):
        PortfolioCategory.objects.get_or_create(slug=slug, defaults={"name": name, "order": order})
    for order, (slug, name) in enumerate(TOPICS):
        RefereeTopic.objects.get_or_create(slug=slug, defaults={"name": name, "order": order})


class Migration(migrations.Migration):
    dependencies = [("professionals", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
