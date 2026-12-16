"""Notification categories and who they are for.

A notification's ``kind`` says what happened; its category groups kinds for the notification center and the
preferences page. Who receives a notification is decided by the user's relationship to the event (they
booked, they organize, they own the stadium, they watch the player...). On top of that, ``relevant`` is a
last guard: a category that makes no sense for an account (a scout can't play, so no booking notes) is
never delivered to it, whatever a call site asks for.
"""
from dataclasses import dataclass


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
    Category("performance", "أدائي", "التقييمات وترشيحات ونتائج أفضل لاعب.", ("rating", "mvp")),
    Category("scouting", "الكشافين", "طلبات التواصل ودعوات التجربة، ونشاط اللاعبين اللي تتابعهم.", ("scout",)),
    Category("stadium", "ملاعبي", "حجوزات ملاعبك وإلغاؤها، واعتماد الملاعب وتقييماتها.", ("stadium",)),
    Category("market", "السوق الرياضي", "طلبات الخدمات وحالتها.", ("service",)),
    Category("professionals", "طاقم المباريات", "طلبات التوظيف، نتائج الأكاديمية، الشارات وتقييمات عملك.", ("pro",)),
    Category("platform", "إعلانات كملنا", "التحديثات المهمة عن المنصة.", ("platform",)),
    Category("admin", "الإدارة", "اللي يحتاج تدخّل الإدارة: ملاعب للاعتماد وبلاغات.", ("admin",), locked=True),
    Category("security", "أمان الحساب", "تغيير كلمة السر وأي شي يخص أمان حسابك.", ("security",), locked=True),
)

BY_SLUG = {c.slug: c for c in CATEGORIES}
OF_KIND = {kind: c for c in CATEGORIES for kind in c.kinds}

PLAYING = {"matches", "bookings", "reminders", "teams", "tournaments", "performance", "scouting", "market", "professionals"}
ALWAYS = {"platform", "security"}
BY_ROLE = {
    "player": PLAYING,
    "organizer": PLAYING,
    "provider": PLAYING,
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


def for_user(user):
    return [BY_SLUG[slug] for slug in relevant(user)]
