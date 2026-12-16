"""Follow-up questions offered after an answer, picked from the tools that answer used (no AI involved)."""

FOLLOW_UPS = {
    "search_matches": ["فيه مباريات بكرة بنفس المدينة؟", "أبي مباراة رسومها أقل", "وش قوانين الانضمام والانسحاب؟"],
    "match_details": ["كيف أنسحب لو ما قدرت أجي؟", "وش مباريات قريبة غيرها؟"],
    "search_stadiums": ["وش الأوقات الفاضية بكرة؟", "كيف ألغي حجز الملعب؟", "أبي ملعب أرخص"],
    "stadium_free_slots": ["كيف أحجز الملعب؟", "وش سياسة الإلغاء؟"],
    "list_tournaments": ["وش شروط تسجيل الفريق في البطولة؟", "وش فرقي؟"],
    "my_profile": ["وش مبارياتي الجاية؟", "رشح لي مباراة تناسب مستواي", "كيف أرفع تقييمي؟"],
    "my_schedule": ["كيف ألغي حجز؟", "فيه مباريات ثانية هالأسبوع؟"],
    "my_teams": ["وش مباريات فريقي الجاية؟", "فيه بطولة مفتوحة تناسب فريقي؟"],
    "team_details": ["فيه بطولة مفتوحة تناسب فريقي؟", "كيف يتوزع اللاعبين على فرق متوازنة؟"],
    "search_services": ["أبي مصور مباريات بمدينتي", "أبي حكم لمباراتنا"],
    "platform_help": ["رشح لي مباراة اليوم", "وش مبارياتي الجاية؟"],
}
DEFAULT = ["وش المباريات المتاحة اليوم؟", "رشح لي بطولة تناسب فريقي", "كيف أرفع تقييمي كلاعب؟"]

ORGANIZER_FOLLOW_UPS = {
    "my_tournaments": ["وش ينتظرني في بطولتي الجاية؟", "أبي حكام لبطولتي", "كيف أعتمد القرعة؟"],
    "tournament_overview": ["أبي معلق لهالبطولة", "وش المباريات اللي تنتظر نتيجتها؟", "كيف أقيّم الطاقم؟"],
    "search_crew": ["أبي مصور بنفس المدينة", "كيف أضيفه لطاقم البطولة؟", "كيف أقيّم الطاقم بعد البطولة؟"],
    "list_tournaments": ["وش بطولاتي الشغالة؟", "كيف أفتح التسجيل؟"],
    "team_details": ["وش طلبات التسجيل اللي تنتظرني؟", "وش شروط قبول الفرق؟"],
    "platform_help": ["وش ينتظرني في بطولاتي؟", "أبي حكام لبطولتي"],
}
ORGANIZER_DEFAULT = ["وش ينتظرني في بطولاتي؟", "أبي حكام ومعلقين لبطولتي", "كيف أنظم القرعة والمواعيد؟"]


PROVIDER_FOLLOW_UPS = {
    "my_requests": ["وش حجوزاتي الجاية؟", "كيف أرسل عرض سعر؟", "متى يتأكد الحجز؟"],
    "my_listings": ["كم يسعّرون غيري نفس خدمتي؟", "كيف أوقف خدمة مؤقتًا؟", "وش الطلبات اللي تنتظر ردي؟"],
    "my_reviews": ["كيف أرد على تقييم؟", "وش الطلبات اللي تنتظر ردي؟"],
    "market_prices": ["وش خدماتي وأسعارها؟", "كيف أعدّل سعر خدمتي؟"],
    "platform_help": ["وش الطلبات اللي تنتظر ردي؟", "وش حجوزاتي الجاية؟"],
}
PROVIDER_DEFAULT = ["وش الطلبات اللي تنتظر ردي؟", "وش حجوزاتي الجاية؟", "كم يسعّرون غيري نفس خدمتي؟"]


def follow_ups(tools_used, limit=3, organizer=False, audience=None):
    audience = audience or ("organizer" if organizer else "player")
    table, default = {"organizer": (ORGANIZER_FOLLOW_UPS, ORGANIZER_DEFAULT),
                      "provider": (PROVIDER_FOLLOW_UPS, PROVIDER_DEFAULT)}.get(audience, (FOLLOW_UPS, DEFAULT))
    picked = []
    for name in tools_used or ():
        for question in table.get(name, ()):
            if question not in picked:
                picked.append(question)
    return (picked or default)[:limit]
