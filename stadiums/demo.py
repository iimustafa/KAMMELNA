"""Demo stadiums and bookings for local development (used by `manage.py seed_demo`)."""
from datetime import time, timedelta
from decimal import Decimal

from django.utils import timezone

from .models import Sport, Stadium, Surface, WorkingHours, create_default_hours

DEMO_STADIUMS = [
    {"name": "ملعب النخبة الخماسي", "sport": Sport.FOOTBALL, "surface": Surface.ARTIFICIAL, "capacity": 10, "city": "الرياض", "district": "حي النرجس",
     "price_per_hour": Decimal("250"), "description": "خماسي بعشب صناعي جديد وإضاءة LED، جنب طريق أنس بن مالك.",
     "has_parking": True, "has_changing_rooms": True, "has_water": True, "hours": (time(16), time(2))},
    {"name": "ملاعب الصقور", "sport": Sport.FOOTBALL, "surface": Surface.ARTIFICIAL, "capacity": 14, "city": "الرياض", "district": "حي الملقا",
     "price_per_hour": Decimal("320"), "slot_minutes": 90, "description": "سباعي مغطى بشبك، مع مدرجات صغيرة وكافيه.",
     "has_parking": True, "has_cafe": True, "has_showers": True, "has_changing_rooms": True, "hours": (time(17), time(1))},
    {"name": "بادل الواجهة", "sport": Sport.PADEL, "surface": Surface.INDOOR, "capacity": 4, "city": "الرياض", "district": "حي حطين",
     "price_per_hour": Decimal("180"), "description": "ملعبين بادل داخلي مكيّف، مضارب للإيجار.",
     "has_parking": True, "has_water": True, "hours": (time(8), time(23))},
    {"name": "ملعب الكورنيش", "sport": Sport.FOOTBALL, "surface": Surface.NATURAL, "capacity": 22, "city": "جدة", "district": "حي الشاطئ",
     "price_per_hour": Decimal("600"), "slot_minutes": 120, "description": "ملعب عشب طبيعي مقاس كامل، مناسب للبطولات.",
     "has_parking": True, "has_changing_rooms": True, "has_showers": True, "hours": (time(16), time(0))},
    {"name": "صالة الدمام للسلة", "sport": Sport.BASKETBALL, "surface": Surface.INDOOR, "capacity": 10, "city": "الدمام", "district": "حي الفيصلية",
     "price_per_hour": Decimal("200"), "description": "صالة سلة بأرضية خشبية ولوحات نتائج.",
     "has_changing_rooms": True, "has_water": True, "hours": (time(15), time(23))},
]


def seed_stadiums(owner, player, stdout=None):
    from bookings.models import Booking

    for data in DEMO_STADIUMS:
        data = dict(data)
        opens, closes = data.pop("hours")
        stadium, created = Stadium.objects.get_or_create(
            owner=owner, name=data["name"], defaults={**data, "status": Stadium.Status.APPROVED},
        )
        create_default_hours(stadium)
        if created:
            WorkingHours.objects.filter(stadium=stadium).update(opens_at=opens, closes_at=closes)
        if stdout:
            stdout.write(f"{'created' if created else 'exists '}  stadium  {stadium.name}")

    # A few bookings so the calendar and dashboards aren't empty.
    first = Stadium.objects.filter(owner=owner).order_by("pk").first()
    if first and not Booking.objects.filter(stadium=first).exists():
        today = timezone.localdate()
        for days, slot_index, who in ((0, 3, player), (1, 2, player), (1, 4, owner), (3, 1, player)):
            slots = [s for s in first.slots_for(today + timedelta(days=days)) if s["available"]]
            if len(slots) > slot_index:
                s = slots[slot_index]
                Booking.objects.create(stadium=first, player=who, start=s["start"], end=s["end"], total_price=first.slot_price)
        if stdout:
            stdout.write(f"created  demo bookings at {first.name}")
