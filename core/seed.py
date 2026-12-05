"""Demo world for the `seed` management command.

Kept separate from the test factories. A fixed random seed makes every run on the same day
identical; dates are relative to today so the history always looks recent. All stock moves
through the real services: receipts bring it in, material orders send it to jobs and take
returns back, so each color's stock equals its receipt lines minus its order lines.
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
from orders.models import Job, MaterialOrder
from orders.services import create_order, update_order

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
        or MaterialOrder.objects.exists()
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
    # History first: its foreign keys protect jobs, variants and users. Deleting an order or
    # receipt cascades to its lines and edit log.
    MaterialOrder.objects.all().delete()
    SupplierReceiptLine.objects.all().delete()
    SupplierReceipt.objects.all().delete()
    Job.objects.all().delete()
    ProductVariant.objects.all().delete()
    Product.objects.all().delete()
    User.objects.filter(is_superuser=False).delete()


@transaction.atomic
def build():
    """Create the demo accounts, catalog, jobs, and six months of receipts and orders.
    Assumes an empty database."""
    rng = random.Random(RANDOM_SEED)
    manager, warehouse = _create_users()
    pars = _create_catalog(rng)
    jobs = _create_jobs(manager, warehouse)
    history = _plan_history(rng, pars, jobs, manager, warehouse, today=timezone.localdate())
    history.save(manager)
    _close_jobs()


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
    """Create products and colors (at zero stock); return each color's normal shelf level."""
    pars = {}
    for name, unit, price, threshold, colors in CATALOG:
        product = Product.objects.create(
            name=name, unit=unit, price=Decimal(price), low_stock_threshold=threshold
        )
        for color, swatch in colors or [("", "")]:
            variant = ProductVariant.objects.create(
                product=product, color=color, swatch=swatch, is_active=(name, color) not in ARCHIVED
            )
            pars[variant] = rng.randint(threshold + 5, threshold * 4 + 20)
    return pars


# (name, customer, days ago it was created, closed?, kind, size). Older jobs are mostly done;
# closed jobs are closed only after all their orders (late returns included) are entered.
# fmt: off
JOBS = [
    ("Henderson Tear-Off",          "Mark & Lisa Henderson",      175, True,  "reroof", 1),
    ("Oak Ridge Elementary Reroof", "Canyon ISD",                 168, True,  "reroof", 2),
    ("Ramirez Hail Claim",          "Sofia Ramirez",              150, True,  "reroof", 1),
    ("Patel Duplex",                "Raj Patel",                  131, True,  "reroof", 1.5),
    ("Westgate Plaza Repairs",      "Westgate Property Mgmt",     117, False, "repair", 1),
    ("Thompson Ranch House",        "Bill Thompson",               96, True,  "reroof", 1),
    ("Lakeside Church Reroof",      "Lakeside Community Church",   84, False, "reroof", 1.5),
    ("Nguyen Garage & Porch",       "Anh Nguyen",                  63, False, "repair", 1),
    ("Miller Storm Damage",         "Dana Miller",                 49, False, "reroof", 1),
    ("Sunset Apartments Bldg C",    "Sunset Apartments LLC",       35, False, "reroof", 1.5),
    ("Garcia Skylight & Valley",    "Luis Garcia",                 18, False, "repair", 1),
    ("Brooks New Construction",     "Brooks Homes",                 6, False, "reroof", 1),
]
# fmt: on


def _create_jobs(manager, warehouse):
    """About a dozen jobs over the last six months, all active for now (see `_close_jobs`)."""
    now = timezone.now()
    jobs = []
    for i, (name, customer, days_ago, _closed, kind, size) in enumerate(JOBS):
        job = Job.objects.create(
            name=name, customer=customer, created_by=manager if i % 3 == 0 else warehouse
        )
        # created_at is auto-set on insert; backdate it so the list looks like real history.
        Job.objects.filter(pk=job.pk).update(created_at=now - timedelta(days=days_ago))
        jobs.append((job, days_ago, kind, size))
    return jobs


def _close_jobs():
    closed = [name for name, _, _, is_closed, _, _ in JOBS if is_closed]
    Job.objects.filter(name__in=closed).update(status=Job.Status.CLOSED)


# ----- Six months of history: receipts and orders, planned day by day -----

SUPPLIERS = [("ABC Supply", "ABC"), ("Beacon Roofing Supply", "BRS"), ("SRS Distribution", "SRS")]
HISTORY_DAYS = 182
# Days into the history when a cycle count found small discrepancies.
STOCK_COUNT_DAYS = (58, 121, 170)
# Low-stock colors aren't reordered in the last weeks, so they run down for the demo.
LOW_STOCK_NO_REORDER_DAYS = 40
REORDER_BELOW = 0.6  # a delivery restocks colors under this share of their shelf level

SHINGLES = ["GAF Timberline HDZ Shingles", "Owens Corning Duration Shingles",
            "CertainTeed Landmark Shingles", "Atlas Pinnacle Pristine Shingles"]  # fmt: skip
RIDGE_CAP = ["GAF Seal-A-Ridge Ridge Cap", "Owens Corning ProEdge Hip & Ridge"]
STARTER = ["GAF Pro-Start Starter Strip", "Owens Corning Starter Strip Plus"]
UNDERLAYMENT = ["GAF FeltBuster Synthetic Underlayment", "#30 Felt Paper"]
ICE_AND_WATER = ["GAF WeatherWatch Ice & Water Shield", "Grace Ice & Water Shield HT"]
COIL_NAILS = ['Coil Roofing Nails 1-1/4"', 'Coil Roofing Nails 1-3/4"']
PIPE_BOOTS = ['Pipe Boot 2"', 'Pipe Boot 3"']


def ceil5(n):
    return -(-n // 5) * 5


class History:
    """Plans receipts and orders in date order against a simulated stock count, so sends never
    take a color below 1 and returns never exceed what the job received. Nothing is written
    until `save`, which replays the plan through the real services."""

    def __init__(self, rng, pars, start, today):
        self.rng, self.pars, self.start, self.today = rng, pars, start, today
        self.stock = dict(pars)  # the opening balance puts every color at its shelf level
        self.active = [v for v in pars if v.is_active]
        self.by_product = defaultdict(list)
        for v in self.active:
            self.by_product[v.product.name].append(v)
        self.low = [v for v in self.active if (v.product.name, v.color) in LOW_STOCK]
        self.events = []  # (date, kind, kwargs, lines) in the order they happened
        self.received = defaultdict(int)  # (job pk, variant pk) -> net units sent to the job

    def pick(self, product_name):
        return self.rng.choice(self.by_product[product_name])

    def stock_count(self, day):
        lines = []
        for variant in self.rng.sample(self.active, self.rng.randint(2, 4)):
            quantity = self.rng.choice([-3, -2, -1, 1, 2])
            if self.stock[variant] + quantity < 1:
                quantity = -quantity
            lines.append((variant, quantity))
            self.stock[variant] += quantity
        kwargs = {
            "type": SupplierReceipt.Type.STOCK_COUNT,
            "notes": "Cycle count: shelf count didn't match the system.",
        }
        self.events.append((day, "receipt", kwargs, lines))

    def delivery(self, day):
        late = day > self.today - timedelta(days=LOW_STOCK_NO_REORDER_DAYS)
        stocked = [v for v in self.active if not (late and v in self.low)]
        lines = [v for v in stocked if self.stock[v] < REORDER_BELOW * self.pars[v]]
        topping_up = [v for v in stocked if v not in lines and self.pars[v] - self.stock[v] >= 5]
        lines += self.rng.sample(topping_up, min(len(topping_up), self.rng.randint(1, 3)))
        if not lines:
            return
        supplier, prefix = self.rng.choice(SUPPLIERS)
        kwargs = {
            "type": SupplierReceipt.Type.DELIVERY,
            "supplier": supplier,
            "reference": f"{prefix}-{self.rng.randint(100000, 999999)}",
        }
        lines = [(v, ceil5(self.pars[v] - self.stock[v])) for v in lines]
        for variant, quantity in lines:
            self.stock[variant] += quantity
        self.events.append((day, "receipt", kwargs, lines))

    def order(self, day, job, wanted, created_by):
        """Send (+) or return (−) what the job wants, as far as stock and history allow."""
        lines = {}
        for variant, quantity in wanted:
            key = (job.pk, variant.pk)
            if quantity > 0:
                quantity = min(quantity, self.stock[variant] - 1)
            else:
                quantity = -min(-quantity, self.received[key])
            if quantity and variant not in lines:
                lines[variant] = quantity
                self.stock[variant] -= quantity
                self.received[key] += quantity
        if lines:
            kwargs = {"job": job, "created_by": created_by}
            self.events.append((day, "order", kwargs, list(lines.items())))

    def finish(self, last_job, created_by):
        """Run the low-stock colors down to their demo level, and top every other color back
        above its threshold on the last delivery, so exactly those colors show as Low."""
        drains = []
        for variant in self.low:
            target = LOW_STOCK[(variant.product.name, variant.color)]
            if self.stock[variant] > target:
                drains.append((variant, self.stock[variant] - target))
        self.order(self.today, last_job, drains, created_by)

        last_delivery = max(
            (e for e in self.events if e[2].get("type") == SupplierReceipt.Type.DELIVERY),
            key=lambda e: e[0],
        )
        lines = dict(last_delivery[3])
        for variant in self.active:
            floor = variant.product.low_stock_threshold + 5
            if variant not in self.low and self.stock[variant] < floor:
                extra = ceil5(floor - self.stock[variant])
                lines[variant] = lines.get(variant, 0) + extra
                self.stock[variant] += extra
        last_delivery[3][:] = list(lines.items())

    def save(self, manager, typo_orders=2):
        """Write the plan through the real services, oldest first. A few orders are entered
        with a typo and fixed straight away, so the edit history has examples."""
        create_receipt(
            received_by=manager,
            type=SupplierReceipt.Type.OPENING_BALANCE,
            notes="Shelf count when RoofStock went live.",
            date=self.start,
            lines=list(self.pars.items()),
        )
        orders = [e for e in self.events if e[1] == "order" and any(q >= 10 for _, q in e[3])]
        typos = {id(e) for e in self.rng.sample(orders, min(typo_orders, len(orders)))}
        # Stable sort: same-day events keep the order they were planned in.
        for event in sorted(self.events, key=lambda e: e[0]):
            day, kind, kwargs, lines = event
            if kind == "receipt":
                create_receipt(received_by=manager, date=day, lines=lines, **kwargs)
                continue
            if id(event) not in typos:
                create_order(date=day, lines=lines, **kwargs)
                continue
            # The first big send was keyed 10 too high; the same person fixes it.
            i = next(i for i, (_, q) in enumerate(lines) if q >= 10)
            keyed = [(v, q + 10 if j == i else q) for j, (v, q) in enumerate(lines)]
            order = create_order(date=day, lines=keyed, **kwargs).order
            update_order(order, edited_by=kwargs["created_by"], lines=lines)


def _plan_history(rng, pars, jobs, manager, warehouse, today):
    """About 6 months of deliveries, cycle counts, and job orders with returns."""
    start = today - timedelta(days=HISTORY_DAYS)
    history = History(rng, pars, start, today)
    wanted_orders = defaultdict(list)  # day -> [(job, [(variant, qty)], created_by)]
    for job, days_ago, kind, size in jobs:
        plan = _reroof_orders if kind == "reroof" else _repair_orders
        for offset, lines in plan(history, size, days_ago):
            day = today - timedelta(days=days_ago - offset)
            if day <= today:
                creator = manager if rng.random() < 0.2 else warehouse
                wanted_orders[day].append((job, lines, creator))

    count_days = {start + timedelta(days=d) for d in STOCK_COUNT_DAYS}
    delivery_days = set()
    day = start + timedelta(days=rng.randint(4, 8))
    while day <= today - timedelta(days=2):
        delivery_days.add(day)
        day += timedelta(days=rng.randint(5, 10))

    day = start
    while day <= today:
        if day in count_days:
            history.stock_count(day)
        if day in delivery_days:
            history.delivery(day)
        for job, lines, creator in wanted_orders[day]:
            history.order(day, job, lines, creator)
        day += timedelta(days=1)
    newest_job = jobs[-1][0]  # active, and started a few days ago
    history.finish(newest_job, warehouse)
    return history


def _reroof_orders(history, size, days_ago):
    """A full reroof: the main load, maybe a top-up, then leftovers returned (some late)."""
    rng, pick = history.rng, history.pick

    def n(low, high):
        return round(rng.randint(low, high) * size)

    shingles, ridge, drip = (
        pick(rng.choice(SHINGLES)),
        pick(rng.choice(RIDGE_CAP)),
        pick("Drip Edge 10 ft"),
    )
    boots = pick(rng.choice(PIPE_BOOTS))
    main = [
        (shingles, n(30, 75)),
        (ridge, n(3, 8)),
        (pick(rng.choice(STARTER)), n(3, 7)),
        (pick(rng.choice(UNDERLAYMENT)), n(4, 10)),
        (pick(rng.choice(ICE_AND_WATER)), rng.randint(2, 5)),
        (drip, n(12, 30)),
        (pick(rng.choice(COIL_NAILS)), n(2, 5)),
        (pick('Cap Nails 1"'), rng.randint(1, 2)),
        (boots, rng.randint(2, 4)),
        (pick("Roofing Sealant 10 oz Tube"), rng.randint(2, 6)),
    ]
    if rng.random() < 0.6:
        main.append((pick("Cobra Ridge Vent 4 ft"), n(4, 10)))
    else:
        main.append((pick("Lomanco 750 Roof Louver"), rng.randint(2, 4)))
    if rng.random() < 0.4:
        main.append((pick("OSB Decking 7/16 in 4x8"), n(8, 30)))
    if rng.random() < 0.5:
        main.append((pick("Step Flashing 4x4x8 (100 ct)"), 1))

    first = rng.randint(1, 3)
    orders = [(first, main)]
    if rng.random() < 0.7:
        top_up = [(shingles, rng.randint(4, 12)), (pick(rng.choice(COIL_NAILS)), 1)]
        if rng.random() < 0.5:
            top_up.append((drip, rng.randint(3, 8)))
        orders.append((first + rng.randint(3, 8), top_up))
    returns = [(shingles, -rng.randint(2, 6)), (drip, -rng.randint(1, 4))]
    if rng.random() < 0.5:
        returns.append((boots, -1))
    # Older jobs sometimes bring leftovers back well after the work is done.
    late = rng.randint(5, 12) if days_ago > 60 and rng.random() < 0.6 else 0
    orders.append((first + rng.randint(9, 16) + late, returns))
    return orders


def _repair_orders(history, size, days_ago):
    """Repairs: a few small orders spread over the job, with the odd return."""
    rng, pick = history.rng, history.pick
    shingles = pick(rng.choice(SHINGLES))
    extras = [
        ("Roofing Sealant 10 oz Tube", 1, 3),
        ("Henry Plastic Roof Cement 5 gal", 1, 1),
        ('Pipe Boot 2"', 1, 2),
        ("Step Flashing 4x4x8 (100 ct)", 1, 1),
        ("Touch-Up Spray Paint", 1, 2),
        ("Counter Flashing 10 ft", 1, 4),
        ('Lead Pipe Flashing 4"', 1, 1),
        ("Valley Flashing 20 in x 50 ft", 1, 1),
        ("Skylight Flashing Kit", 1, 1),
    ]
    orders = []
    day = rng.randint(1, 4)
    while day < days_ago:
        lines = [(shingles, rng.randint(2, 8))]
        for name, low, high in rng.sample(extras, rng.randint(1, 3)):
            lines.append((pick(name), rng.randint(low, high)))
        orders.append((day, lines))
        if rng.random() < 0.4:
            orders.append((day + rng.randint(2, 5), [(shingles, -rng.randint(1, 2))]))
        day += rng.randint(12, 30)
    return orders
