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


def follow_ups(tools_used, limit=3):
    picked = []
    for name in tools_used or ():
        for question in FOLLOW_UPS.get(name, ()):
            if question not in picked:
                picked.append(question)
    return (picked or DEFAULT)[:limit]
