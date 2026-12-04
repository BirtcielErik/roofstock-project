"""Demo world for the `seed` management command.

Kept separate from the test factories. A fixed random seed makes every run on the same day
identical; dates are relative to today so the history always looks recent. All stock comes
from receipts created through the real receipt service. Phase 7 adds orders against the jobs.
"""

import random
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from accounts.models import User
from inventory.models import Product, ProductVariant, SupplierReceipt, SupplierReceiptLine
from inventory.services import create_receipt
from orders.models import Job

DEMO_PASSWORD = "roofstock-demo"
DEMO_USERNAMES = ("manager", "user")
RANDOM_SEED = 3312

# Swatch hex values shared across brands.
CHARCOAL = ("Charcoal", "#3a3a3a")
WEATHERED_WOOD = ("Weathered Wood", "#7d6e5d")
PEWTER_GRAY = ("Pewter Gray", "#8a8d8f")
ONYX_BLACK = ("Onyx Black", "#1c1c1c")
DRIFTWOOD = ("Driftwood", "#a39382")
ESTATE_GRAY = ("Estate Gray", "#6e6e6e")
WHITE = ("White", "#f5f5f5")
BROWN = ("Brown", "#6b4423")
BLACK = ("Black", "#111111")

B, R, X, P, E = (Product.Unit.BUNDLE, Product.Unit.ROLL, Product.Unit.BOX,
                 Product.Unit.PIECE, Product.Unit.EACH)  # fmt: skip

# (name, unit, price, low-stock threshold, [(color, swatch), ...]); no colors = single color.
# fmt: off
CATALOG = [
    # Shingles, ridge cap and starter
    ("GAF Timberline HDZ Shingles", B, "42.50", 30,
     [CHARCOAL, WEATHERED_WOOD, PEWTER_GRAY, ("Barkwood", "#5b4434"), ("Hickory", "#8b5a2b"),
      ("Shakewood", "#9c7a54")]),
    ("Owens Corning Duration Shingles", B, "41.00", 30,
     [ONYX_BLACK, DRIFTWOOD, ESTATE_GRAY, ("Teak", "#6f5038")]),
    ("CertainTeed Landmark Shingles", B, "39.75", 20,
     [("Moire Black", "#2b2b2b"), WEATHERED_WOOD, ("Heather Blend", "#6b5a5e")]),
    ("Atlas Pinnacle Pristine Shingles", B, "40.25", 15,
     [("Pristine Black", "#222222"), WEATHERED_WOOD]),
    ("GAF Seal-A-Ridge Ridge Cap", B, "68.00", 10, [CHARCOAL, WEATHERED_WOOD, PEWTER_GRAY]),
    ("Owens Corning ProEdge Hip & Ridge", B, "64.50", 8, [ONYX_BLACK, DRIFTWOOD, ESTATE_GRAY]),
    ("GAF Pro-Start Starter Strip", B, "54.00", 10, []),
    ("Owens Corning Starter Strip Plus", B, "52.00", 8, []),
    # Underlayment
    ("GAF FeltBuster Synthetic Underlayment", R, "95.00", 8, []),
    ("GAF WeatherWatch Ice & Water Shield", R, "118.00", 6, []),
    ("Grace Ice & Water Shield HT", R, "165.00", 4, []),
    ("#30 Felt Paper", R, "28.00", 10, []),
    # Metal and flashing
    ("Drip Edge 10 ft", P, "9.75", 40, [WHITE, BROWN, BLACK, ("Bronze", "#4e3b2a")]),
    ("Gutter Apron 10 ft", P, "11.50", 20, [WHITE, BROWN]),
    ("Counter Flashing 10 ft", P, "13.25", 10, []),
    ("Step Flashing 4x4x8 (100 ct)", X, "32.00", 6, []),
    ("Valley Flashing 20 in x 50 ft", R, "89.00", 3, [("Galvanized", "#b8bcc0"), BROWN]),
    # Ventilation and penetrations
    ("Cobra Ridge Vent 4 ft", P, "16.50", 20, []),
    ("Lomanco 750 Roof Louver", E, "24.00", 6, [BLACK, BROWN, WEATHERED_WOOD]),
    ('Pipe Boot 2"', E, "12.50", 12, []),
    ('Pipe Boot 3"', E, "14.00", 12, []),
    ('Lead Pipe Flashing 4"', E, "22.00", 4, []),
    ("Skylight Flashing Kit", E, "85.00", 2, []),
    # Fasteners
    ('Coil Roofing Nails 1-1/4"', X, "38.00", 10, []),
    ('Coil Roofing Nails 1-3/4"', X, "42.00", 6, []),
    ('Cap Nails 1"', X, "24.00", 8, []),
    ("Plastic Cap Staples", X, "46.00", 4, []),
    # Sealants, touch-up and decking
    ("Roofing Sealant 10 oz Tube", E, "7.25", 24, [BLACK, BROWN, ("Clear", "#d9e6ec")]),
    ("Henry Plastic Roof Cement 5 gal", E, "48.00", 3, []),
    ("Touch-Up Spray Paint", E, "8.50", 12, [CHARCOAL, WEATHERED_WOOD, BLACK]),
    ("OSB Decking 7/16 in 4x8", P, "18.75", 40, []),
]
# fmt: on

# Colors deliberately left at or below their threshold, so "Low" shows up in the demo.
LOW_STOCK = {
    ("GAF Timberline HDZ Shingles", "Barkwood"): 6,
    ("GAF Seal-A-Ridge Ridge Cap", "Pewter Gray"): 2,
    ("Cobra Ridge Vent 4 ft", ""): 3,
    ("Grace Ice & Water Shield HT", ""): 2,
}
# Discontinued color that still has stock on the shelf.
ARCHIVED = {("GAF Timberline HDZ Shingles", "Hickory")}


def has_existing_data() -> bool:
    """Anything a seed run could clobber. A lone superuser doesn't count."""
    return (
        Product.objects.exists()
        or SupplierReceipt.objects.exists()
        or Job.objects.exists()
        or User.objects.filter(is_superuser=False).exists()
    )


def superuser_name_clashes() -> list[str]:
    """Superusers holding a demo username; reset keeps them, so build would collide."""
    return sorted(
        User.objects.filter(is_superuser=True, username__in=DEMO_USERNAMES).values_list(
            "username", flat=True
        )
    )


@transaction.atomic
def reset():
    """Remove existing data so `build()` can run again. Superusers are never deleted."""
    # History first: its foreign keys protect variants and users.
    SupplierReceiptLine.objects.all().delete()
    SupplierReceipt.objects.all().delete()
    Job.objects.all().delete()
    ProductVariant.objects.all().delete()
    Product.objects.all().delete()
    User.objects.filter(is_superuser=False).delete()


@transaction.atomic
def build():
    """Create the demo accounts, catalog, receipt history and jobs. Assumes an empty database."""
    rng = random.Random(RANDOM_SEED)
    manager, warehouse = _create_users()
    targets = _create_catalog(rng)
    _create_receipts(rng, manager, targets, today=timezone.localdate())
    _create_jobs(manager, warehouse)


def _create_users():
    manager = User(
        username="manager",
        first_name="Morgan",
        last_name="Hale",
        role=User.Role.MANAGER,
        is_staff=True,
    )
    warehouse = User(
        username="user",
        first_name="Casey",
        last_name="Ortiz",
        role=User.Role.WAREHOUSE,
    )
    for user in (manager, warehouse):
        user.set_password(DEMO_PASSWORD)
        user.save()
    return manager, warehouse


def _create_catalog(rng) -> dict[ProductVariant, int]:
    """Create products and colors (at zero stock); return each color's target stock today."""
    targets = {}
    for name, unit, price, threshold, colors in CATALOG:
        product = Product.objects.create(
            name=name, unit=unit, price=Decimal(price), low_stock_threshold=threshold
        )
        for color, swatch in colors or [("", "")]:
            key = (name, color)
            variant = ProductVariant.objects.create(
                product=product, color=color, swatch=swatch, is_active=key not in ARCHIVED
            )
            targets[variant] = LOW_STOCK.get(key, rng.randint(threshold + 5, threshold * 4 + 20))
    return targets


SUPPLIERS = [("ABC Supply", "ABC"), ("Beacon Roofing Supply", "BRS"), ("SRS Distribution", "SRS")]
HISTORY_DAYS = 182
# Days into the history when a cycle count found small discrepancies.
STOCK_COUNT_DAYS = (58, 121, 170)


def _create_receipts(rng, manager, targets, today):
    """About 6 months of receipts that land every color exactly on its target stock.

    Deliveries and stock-count adjustments are planned first; the opening balance is whatever
    is left over. Each color keeps at least 1 + (its negative adjustments) in the opening
    balance, so its stock never dips below 1 along the way. Orders (Phase 7) don't exist yet.
    """
    start = today - timedelta(days=HISTORY_DAYS)
    active = [v for v in targets if v.is_active]
    planned = defaultdict(int)  # net quantity from receipts after the opening balance
    reserve = defaultdict(int)  # stock removed by negative adjustments

    def room(variant):
        return targets[variant] - 1 - reserve[variant] - planned[variant]

    def add(lines, variant, quantity):
        lines.append((variant, quantity))
        planned[variant] += quantity
        if quantity < 0:
            reserve[variant] -= quantity

    events = []  # (date, receipt kwargs, lines)

    for offset in STOCK_COUNT_DAYS:
        lines = []
        for variant in rng.sample(active, rng.randint(2, 4)):
            quantity = rng.choice([-3, -2, -1, 1, 2])
            # A found-stock adjustment needs room under the target; otherwise flip it.
            add(lines, variant, quantity if quantity <= room(variant) else -quantity)
        kwargs = {
            "type": SupplierReceipt.Type.STOCK_COUNT,
            "notes": "Cycle count: shelf count didn't match the system.",
        }
        events.append((start + timedelta(days=offset), kwargs, lines))

    day = start + timedelta(days=rng.randint(4, 8))
    while day <= today - timedelta(days=2):
        supplier, prefix = rng.choice(SUPPLIERS)
        lines = []
        for variant in rng.sample(active, rng.randint(3, 7)):
            quantity = 5 * rng.randint(1, max(2, variant.product.low_stock_threshold // 5))
            if quantity <= room(variant):
                add(lines, variant, quantity)
        if lines:
            kwargs = {
                "type": SupplierReceipt.Type.DELIVERY,
                "supplier": supplier,
                "reference": f"{prefix}-{rng.randint(100000, 999999)}",
            }
            events.append((day, kwargs, lines))
        day += timedelta(days=rng.randint(5, 10))

    opening = [(v, targets[v] - planned[v]) for v in targets]
    create_receipt(
        received_by=manager,
        type=SupplierReceipt.Type.OPENING_BALANCE,
        notes="Shelf count when RoofStock went live.",
        date=start,
        lines=opening,
    )
    for date, kwargs, lines in sorted(events, key=lambda event: event[0]):
        create_receipt(received_by=manager, date=date, lines=lines, **kwargs)


# (name, customer, days ago it was created, closed?). Older jobs are mostly finished.
# fmt: off
JOBS = [
    ("Henderson Tear-Off",          "Mark & Lisa Henderson",      175, True),
    ("Oak Ridge Elementary Reroof", "Canyon ISD",                 168, True),
    ("Ramirez Hail Claim",          "Sofia Ramirez",              150, True),
    ("Patel Duplex",                "Raj Patel",                  131, True),
    ("Westgate Plaza Repairs",      "Westgate Property Mgmt",     117, False),
    ("Thompson Ranch House",        "Bill Thompson",               96, True),
    ("Lakeside Church Reroof",      "Lakeside Community Church",   84, False),
    ("Nguyen Garage & Porch",       "Anh Nguyen",                  63, False),
    ("Miller Storm Damage",         "Dana Miller",                 49, False),
    ("Sunset Apartments Bldg C",    "Sunset Apartments LLC",       35, False),
    ("Garcia Skylight & Valley",    "Luis Garcia",                 18, False),
    ("Brooks New Construction",     "Brooks Homes",                 6, False),
]
# fmt: on


def _create_jobs(manager, warehouse):
    """About a dozen jobs over the last six months; the older ones are mostly closed."""
    now = timezone.now()
    for i, (name, customer, days_ago, closed) in enumerate(JOBS):
        job = Job.objects.create(
            name=name,
            customer=customer,
            status=Job.Status.CLOSED if closed else Job.Status.ACTIVE,
            created_by=manager if i % 3 == 0 else warehouse,
        )
        # created_at is auto-set on insert; backdate it so the list looks like real history.
        Job.objects.filter(pk=job.pk).update(created_at=now - timedelta(days=days_ago))
