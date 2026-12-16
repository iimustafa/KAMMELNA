"""Everything the jersey customizer can offer, as data. The editor (static/js/kits.js) draws from the same lists
(sent to the page as JSON), and schema.py validates saved designs against them. Adding a pattern means adding an
entry here and a drawing function in kits.js."""

SPORTS = [("football", "كرة قدم"), ("futsal", "صالات")]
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
        "logoSpots": LOGO_SPOTS, "defaults": DEFAULT_CONFIG,
    }
