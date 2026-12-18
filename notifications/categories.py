"""Notification categories and who they are for.

A notification's ``kind`` says what happened; its category groups kinds for the notification center and the
preferences page. Who receives a notification is decided by the user's relationship to the event (they
booked, they organize, they own the stadium, they watch the player...). On top of that, ``relevant`` is a
last guard: a category that makes no sense for an account (a scout can't play, so no booking notes) is
never delivered to it, whatever a call site asks for.
"""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Category:
    slug: str
    label: str
    hint: str
    kinds: tuple
    locked: bool = False  # account safety: can't be switched off


CATEGORIES = (
    Category("matches", "المباريات", "انضمامك، قائمة الانتظار، الإلغاء، ومن ينضم لمبارياتك اللي تنظّمها.", ("match", "waitlist")),
    Category("bookings", "الحجوزات", "تأكيد حجوزاتك وإلغاؤها وردّ الملعب عليها.", ("booking",)),
    Category("reminders", "التذكيرات", "تذكير قبل مبارياتك وحجوزاتك.", ("reminder",)),
    Category("teams", "الفرق", "الدعوات والأعضاء والقيادة.", ("team",)),
    Category("tournaments", "البطولات", "التسجيل والجدول والنتائج، وتسجيل الفرق في بطولاتك.", ("tournament",)),
    Category("performance", "أدائي", "التقييمات ونتائج أفضل لاعب والإنجازات اللي تفتحها.", ("rating", "mvp", "achievement")),
    Category("scouting", "الكشافين", "طلبات التواصل ودعوات التجربة، ونشاط اللاعبين اللي تتابعهم.", ("scout",)),
    Category("stadium", "ملاعبي", "حجوزات ملاعبك وإلغاؤها، واعتماد الملاعب وتقييماتها.", ("stadium",)),
    Category("market", "السوق الرياضي", "طلبات الخدمات وحالتها.", ("service",)),
    Category("professionals", "طاقم المباريات", "طلبات التوظيف، نتائج الأكاديمية، الشارات وتقييمات عملك.", ("pro",)),
    Category("platform", "إعلانات تقسيمة", "التحديثات المهمة عن المنصة.", ("platform",)),
    Category("admin", "الإدارة", "اللي يحتاج تدخّل الإدارة: ملاعب للاعتماد وبلاغات.", ("admin",), locked=True),
    Category("security", "أمان الحساب", "تغيير كلمة السر وأي شي يخص أمان حسابك.", ("security",), locked=True),
)

BY_SLUG = {c.slug: c for c in CATEGORIES}
OF_KIND = {kind: c for c in CATEGORIES for kind in c.kinds}

PLAYING = {"matches", "bookings", "reminders", "teams", "tournaments", "performance", "scouting", "market", "professionals"}
ALWAYS = {"platform", "security"}
# Organizers don't play: no matches, bookings, reminders, teams, performance or scouts. They hear about their
# tournaments, the crew they invite and what they order from the market. Providers hear about requests on their
# listings and on their crew profile (their booking reminders come in those same categories).
ORGANIZING = {"tournaments", "professionals", "market"}
PROVIDING = {"market", "professionals"}
BY_ROLE = {
    "player": PLAYING,
    "organizer": ORGANIZING,
    "provider": PROVIDING,
    "stadium_owner": {"stadium", "market"},
    "scout": {"scouting"},
}


def of_kind(kind):
    return OF_KIND.get(kind, BY_SLUG["platform"])


def relevant(user):
    """The category slugs this account can receive, in display order."""
    if user.is_staff or user.is_superuser:
        slugs = PLAYING | {"stadium", "admin"}
    else:
        slugs = BY_ROLE.get(user.role, PLAYING)
    slugs = slugs | ALWAYS
    return [c.slug for c in CATEGORIES if c.slug in slugs]


# The same category reads differently for each kind of account.
ROLE_TEXT = {
    "organizer": {
        "tournaments": ("بطولاتي", "طلبات تسجيل الفرق، الفرق اللي تنسحب، قفل التسجيل وانتهاء البطولة."),
        "professionals": ("طاقم البطولات", "ردود الحكام والمعلقين والمصورين على دعواتك، وتذكير قبل شغلهم."),
        "market": ("طلباتي من السوق", "عروض الأسعار وقبول طلباتك وإلغاؤها من مقدمي الخدمات."),
    },
    "provider": {
        "market": ("طلبات خدماتي", "طلبات جديدة على خدماتك، قبول عروضك، تأكيد الحجوزات وإلغاؤها، التذكير قبل الشغل وتقييمات العملاء."),
        "professionals": ("ملفي في الطاقم", "طلبات على ملفك في طاقم المباريات، نتائج الأكاديمية والشارات وتقييمات عملك."),
    },
}


def worded(category, user):
    """The category as this user's kind of account calls it."""
    texts = {} if user.is_staff or user.is_superuser else ROLE_TEXT.get(user.role, {})
    if category.slug not in texts:
        return category
    label, hint = texts[category.slug]
    return replace(category, label=label, hint=hint)


def for_user(user):
    """The user's categories, worded for their kind of account."""
    return [worded(BY_SLUG[slug], user) for slug in relevant(user)]
