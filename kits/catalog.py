"""Everything the jersey customizer can offer, as data. The editor (static/js/kits.js) draws from the same lists
(sent to the page as JSON), and schema.py validates saved designs against them. Adding a pattern means adding an
entry here and a drawing function in kits.js."""

SPORTS = [("football", "كرة قدم")]  # football pitches only
KIT_TYPES = [("home", "طقم أساسي"), ("away", "طقم احتياطي"), ("third", "طقم ثالث"), ("training", "طقم تمارين"),
             ("goalkeeper", "طقم حارس")]

# Base designs. "density" is how many stripes/blocks the pattern repeats (where it applies).
TEMPLATES = [
    {"id": "plain", "label": "سادة", "density": False},
    {"id": "vstripes", "label": "خطوط طولية", "density": True},
    {"id": "hoops", "label": "خطوط عرضية", "density": True},
    {"id": "pinstripes", "label": "خطوط رفيعة", "density": True},
    {"id": "gradient", "label": "تدرّج", "density": False},
    {"id": "split", "label": "نصفين", "density": False},
    {"id": "sash", "label": "وشاح مائل", "density": False},
    {"id": "chevron", "label": "سهم", "density": True},
    {"id": "checks", "label": "مربعات", "density": True},
    {"id": "panels", "label": "جوانب ملونة", "density": False},
]
COLLARS = [("crew", "دائرية"), ("vneck", "على شكل V"), ("polo", "بولو"), ("mandarin", "ياقة واقفة")]
SLEEVES = [("short", "كم قصير"), ("long", "كم طويل")]
# Fonts already loaded by the site (base.html); nothing new is introduced.
FONTS = [("display", "عريض (Alexandria)", "Alexandria"), ("digits", "رياضي (Oswald)", "Oswald"),
         ("plex", "هادي (IBM Plex)", "IBM Plex Sans Arabic")]
NUMBER_STYLES = [("solid", "مصمت"), ("outline", "محدد"), ("shadow", "بظل")]
LOGO_SPOTS = [("left", "على اليسار"), ("right", "على اليمين"), ("center", "بالنص")]
# Built-in crests, drawn by kits.js when no logo is uploaded. Original shapes; no real club's badge.
CRESTS = [("none", "بدون"), ("shield", "درع ونجمة"), ("round", "دائري"), ("hex", "سداسي"), ("falcon", "جناح الصقر"), ("crown", "تاج")]

COLOR_KEYS = ("main", "secondary", "accent", "sleeve", "collar", "pattern", "name", "number", "shorts", "socks")

DEFAULT_CONFIG = {
    "sport": "football",
    "kit_type": "home",
    "template": "vstripes",
    "density": 6,
    "colors": {"main": "#7b3cff", "secondary": "#19f2b4", "accent": "#ffffff", "sleeve": "#7b3cff", "collar": "#ffffff",
               "pattern": "#19f2b4", "name": "#ffffff", "number": "#ffffff", "shorts": "#14121c", "socks": "#7b3cff"},
    "collar": "crew",
    "sleeve": "short",
    "team_name": "",
    "player_name": "",
    "number": "10",
    "captain": False,
    "name_font": "display",
    "number_font": "digits",
    "number_style": "solid",
    "name_size": 100,
    "number_size": 100,
    "number_offset": 0,
    "logo_spot": "left",
    "crest": "none",
    "sponsor_text": "",
    "logo_size": 100,
    "sponsor_size": 100,
    "show_shorts": True,
    "show_socks": True,
}


def as_json():
    """What the editor needs, in one object."""
    return {
        "sports": SPORTS, "kitTypes": KIT_TYPES, "templates": TEMPLATES, "collars": COLLARS, "sleeves": SLEEVES,
        "fonts": [[key, label, family] for key, label, family in FONTS], "numberStyles": NUMBER_STYLES,
        "logoSpots": LOGO_SPOTS, "crests": CRESTS, "defaults": DEFAULT_CONFIG,
        "presets": [{"id": p["id"], "label": p["label"], "group": p["group"], "config": preset_config(p["id"])} for p in PRESETS],
    }


def _kit(main, pattern, secondary, accent, *, template="plain", density=6, sleeve=None, collar=None, shorts=None, socks=None,
         number=None, name=None, crest="shield", sponsor="", collar_style="crew"):
    return {
        "template": template, "density": density, "collar": collar_style, "crest": crest, "sponsor_text": sponsor,
        "colors": {"main": main, "pattern": pattern, "secondary": secondary, "accent": accent, "sleeve": sleeve or main,
                   "collar": collar or accent, "name": name or accent, "number": number or accent, "shorts": shorts or main,
                   "socks": socks or main},
    }


# Ready-made kits. The colours and patterns recall well-known Saudi and international kits; the names, crests and
# sponsors are made up, so no club's or sponsor's trademark is used.
PRESETS = [
    {"id": "royal-blue", "group": "saudi", "label": "الأزرق الملكي",
     "config": _kit("#0b3fa8", "#1552d1", "#ffffff", "#ffffff", shorts="#ffffff", socks="#0b3fa8", crest="round", sponsor="سحاب")},
    {"id": "sun-yellow", "group": "saudi", "label": "الأصفر والأزرق",
     "config": _kit("#f7d117", "#0a3a8c", "#0a3a8c", "#0a3a8c", template="panels", sleeve="#0a3a8c", shorts="#0a3a8c", socks="#f7d117",
                    crest="crown", sponsor="مدار", collar_style="vneck")},
    {"id": "green-royal", "group": "saudi", "label": "الأخضر الملكي",
     "config": _kit("#0b7a3b", "#0e9447", "#ffffff", "#ffffff", template="gradient", shorts="#ffffff", socks="#0b7a3b", crest="falcon", sponsor="واحة")},
    {"id": "tiger-stripes", "group": "saudi", "label": "المخطط الأصفر والأسود",
     "config": _kit("#111111", "#f5c400", "#f5c400", "#f5c400", template="vstripes", density=6, shorts="#111111", socks="#111111",
                    crest="shield", sponsor="رمال", number="#111111")},
    {"id": "green-red", "group": "saudi", "label": "الأخضر والأحمر",
     "config": _kit("#0f7b3f", "#d71f26", "#d71f26", "#ffffff", template="sash", shorts="#ffffff", socks="#0f7b3f", crest="hex", sponsor="نخيل")},
    {"id": "maroon-white", "group": "saudi", "label": "العنابي والأبيض",
     "config": _kit("#7a1430", "#ffffff", "#ffffff", "#ffffff", template="chevron", density=4, shorts="#7a1430", socks="#ffffff",
                    crest="shield", sponsor="سدير", number="#ffffff")},
    {"id": "white-gold", "group": "world", "label": "الأبيض الملكي",
     "config": _kit("#ffffff", "#f1f1f1", "#c9a44c", "#c9a44c", collar="#c9a44c", shorts="#ffffff", socks="#ffffff", number="#1d2a5b",
                    name="#1d2a5b", crest="crown", sponsor="فجر", collar_style="polo")},
    {"id": "blaugrana", "group": "world", "label": "الأزرق والعنابي",
     "config": _kit("#004d98", "#a50044", "#edbb00", "#edbb00", template="vstripes", density=5, shorts="#004d98", socks="#a50044",
                    crest="shield", sponsor="مرسى", number="#edbb00")},
    {"id": "red-white-sleeves", "group": "world", "label": "الأحمر بأكمام بيضاء",
     "config": _kit("#db0007", "#db0007", "#ffffff", "#ffffff", sleeve="#ffffff", shorts="#ffffff", socks="#db0007", crest="round",
                    sponsor="شروق")},
    {"id": "sky-blue", "group": "world", "label": "السماوي",
     "config": _kit("#6cabdd", "#8cc0e8", "#1c2c5b", "#ffffff", shorts="#ffffff", socks="#6cabdd", crest="round", sponsor="أفق",
                    collar="#1c2c5b")},
    {"id": "zebra", "group": "world", "label": "المخطط الأبيض والأسود",
     "config": _kit("#ffffff", "#111111", "#111111", "#111111", template="vstripes", density=8, shorts="#111111", socks="#ffffff",
                    crest="hex", sponsor="سدرة", number="#111111", name="#111111")},
    {"id": "red-black", "group": "world", "label": "المخطط الأحمر والأسود",
     "config": _kit("#c8102e", "#111111", "#111111", "#ffffff", template="vstripes", density=8, shorts="#ffffff", socks="#111111",
                    crest="shield", sponsor="جمر")},
    {"id": "yellow-black", "group": "world", "label": "الأصفر بأكمام سوداء",
     "config": _kit("#fde100", "#fde100", "#111111", "#111111", sleeve="#111111", shorts="#111111", socks="#fde100", crest="falcon",
                    sponsor="برق", number="#111111", name="#111111")},
    {"id": "classic-red", "group": "world", "label": "الأحمر الكلاسيكي",
     "config": _kit("#c8102e", "#a00d24", "#ffffff", "#ffffff", template="pinstripes", density=12, shorts="#c8102e", socks="#c8102e",
                    crest="crown", sponsor="نجم")},
]
PRESET_GROUPS = [("saudi", "مستوحاة من أطقم سعودية"), ("world", "مستوحاة من أطقم عالمية")]


def preset_config(preset_id):
    """A complete design config for a ready-made kit, or None if there's no such preset."""
    import copy

    for preset in PRESETS:
        if preset["id"] == preset_id:
            config = copy.deepcopy(DEFAULT_CONFIG)
            extra = copy.deepcopy(preset["config"])
            config["colors"].update(extra.pop("colors"))
            config.update(extra)
            return config
    return None
