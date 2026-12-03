"""Demo world for the `seed` management command.

Kept separate from the test factories. A fixed random seed makes every run identical.
Later phases extend `build()` with receipts, jobs and orders.
"""

import random
from decimal import Decimal

from django.db import transaction

from accounts.models import User
from inventory.models import Product, ProductVariant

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
    return Product.objects.exists() or User.objects.filter(is_superuser=False).exists()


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
    ProductVariant.objects.all().delete()
    Product.objects.all().delete()
    User.objects.filter(is_superuser=False).delete()


@transaction.atomic
def build():
    """Create the demo accounts and catalog. Assumes an empty (non-superuser) database."""
    rng = random.Random(RANDOM_SEED)
    _create_users()
    _create_catalog(rng)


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


def _create_catalog(rng):
    # TEMPORARY (Phase 2): stock is set directly on variants. Phase 3 replaces this with
    # "Opening balance" receipts created through the receipt service.
    for name, unit, price, threshold, colors in CATALOG:
        product = Product.objects.create(
            name=name, unit=unit, price=Decimal(price), low_stock_threshold=threshold
        )
        for color, swatch in colors or [("", "")]:
            key = (name, color)
            quantity = LOW_STOCK.get(key, rng.randint(threshold + 5, threshold * 4 + 20))
            ProductVariant.objects.create(
                product=product,
                color=color,
                swatch=swatch,
                quantity=quantity,
                is_active=key not in ARCHIVED,
            )
