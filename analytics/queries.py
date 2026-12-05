"""Read-only query functions behind the Analytics dashboard. No models live in this app.

Every figure is net material **cost** at the price saved on each order line (sends add,
returns subtract), over one ``Slice``: an inclusive date range and an optional product.
The reorder list is the exception: it always looks at the last 8 weeks.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Q, Sum
from django.utils import timezone

from inventory.models import Product, ProductVariant
from orders.models import Job, MaterialOrderLine

ZERO = Decimal("0")

# Date-range choices for the filter row: key -> label. "ytd" is year to date.
RANGES = {
    "30": "Last 30 days",
    "90": "Last 90 days",
    "182": "Last 6 months",
    "ytd": "Year to date",
}
DEFAULT_RANGE = "90"


@dataclass(frozen=True)
class Slice:
    """The dashboard filter: an inclusive date range and an optional single product."""

    start: date
    end: date
    product: Product | None = None


def slice_for(range_key: str, product: Product | None = None, today: date | None = None) -> Slice:
    """The slice for a filter-row choice, ending today. Unknown keys fall back to the default."""
    today = today or timezone.localdate()
    if range_key == "ytd":
        start = today.replace(month=1, day=1)
    else:
        days = int(range_key if range_key in RANGES else DEFAULT_RANGE)
        start = today - timedelta(days=days - 1)
    return Slice(start=start, end=today, product=product)


# Net cost of a line at its saved price; returns (negative quantities) come out negative.
LINE_COST = ExpressionWrapper(
    F("quantity") * F("unit_price"), output_field=DecimalField(max_digits=14, decimal_places=2)
)
SENT = Q(quantity__gt=0)
RETURNED = Q(quantity__lt=0)


def order_lines(s: Slice):
    """Order lines dated inside the slice, narrowed to its product if one is chosen."""
    lines = MaterialOrderLine.objects.filter(order__date__range=(s.start, s.end))
    if s.product is not None:
        lines = lines.filter(variant__product=s.product)
    return lines


# Per-group totals shared by the usage and job breakdowns.
USAGE = {
    "sent": Sum("quantity", filter=SENT, default=0),
    "returned": -Sum("quantity", filter=RETURNED, default=0),
    "net": Sum("quantity", default=0),
    "cost": Sum(LINE_COST, default=ZERO),
}


# ---------------------------------------------------------------- summary tiles


@dataclass(frozen=True)
class Summary:
    net_cost: Decimal
    sent_cost: Decimal = ZERO
    returned_cost: Decimal = ZERO  # positive: the value that came back
    order_count: int = 0
    jobs_supplied: int = 0
    active_jobs: int = 0  # of the jobs supplied, those still active

    @property
    def return_rate(self) -> Decimal | None:
        """Share of the material value sent that came back, or None if nothing was sent."""
        return self.returned_cost / self.sent_cost if self.sent_cost else None


def summary(s: Slice) -> Summary:
    totals = order_lines(s).aggregate(
        net_cost=Sum(LINE_COST, default=ZERO),
        sent_cost=Sum(LINE_COST, filter=SENT, default=ZERO),
        returned_cost=-Sum(LINE_COST, filter=RETURNED, default=ZERO),
        order_count=Count("order", distinct=True),
        jobs_supplied=Count("order__job", distinct=True),
        active_jobs=Count(
            "order__job", filter=Q(order__job__status=Job.Status.ACTIVE), distinct=True
        ),
    )
    return Summary(**totals)


# ---------------------------------------------------------------- usage by product / color


@dataclass(frozen=True)
class UsageRow:
    label: str  # product name, or color when one product is selected
    unit: str
    sent: int
    returned: int
    net: int
    cost: Decimal


def usage(s: Slice) -> list[UsageRow]:
    """Usage per product, or per color of the chosen product; highest cost first."""
    if s.product is None:
        group = {"label": F("variant__product__name"), "unit": F("variant__product__unit")}
        keys = ("variant__product",)
    else:
        group = {"label": F("variant__color"), "unit": F("variant__product__unit")}
        keys = ("variant",)
    rows = order_lines(s).values(*keys).annotate(**group, **USAGE).order_by("-cost", "label")
    return [
        UsageRow(
            label=r["label"] or "Standard",  # a blank color means single color
            unit=r["unit"],
            sent=r["sent"],
            returned=r["returned"],
            net=r["net"],
            cost=r["cost"],
        )
        for r in rows
    ]


# ---------------------------------------------------------------- weekly trend


@dataclass(frozen=True)
class WeekRow:
    start: date
    cost: Decimal
    units: int  # net units; only meaningful when one product is selected


def weekly(s: Slice) -> list[WeekRow]:
    """Net cost and units per 7-day week from the slice start; empty weeks show zero.

    The last week may be shorter, since the range ends today.
    """
    starts = []
    week = s.start
    while week <= s.end:
        starts.append(week)
        week += timedelta(days=7)
    costs = dict.fromkeys(starts, ZERO)
    units = dict.fromkeys(starts, 0)
    by_day = (
        order_lines(s)
        .values("order__date")
        .annotate(cost=Sum(LINE_COST, default=ZERO), units=Sum("quantity", default=0))
    )
    for row in by_day:
        bucket = starts[(row["order__date"] - s.start).days // 7]
        costs[bucket] += row["cost"]
        units[bucket] += row["units"]
    return [WeekRow(start=w, cost=costs[w], units=units[w]) for w in starts]


# ---------------------------------------------------------------- job costing


@dataclass(frozen=True)
class JobRow:
    job_id: int
    name: str
    customer: str
    is_active: bool
    orders: int
    net: int
    returned_cost: Decimal  # positive
    cost: Decimal
    last_order: date


def job_costs(s: Slice) -> list[JobRow]:
    """Net material cost per job in the slice, highest first."""
    rows = (
        order_lines(s)
        .values("order__job")
        .annotate(
            name=F("order__job__name"),
            customer=F("order__job__customer"),
            status=F("order__job__status"),
            orders=Count("order", distinct=True),
            net=Sum("quantity", default=0),
            returned_cost=-Sum(LINE_COST, filter=RETURNED, default=ZERO),
            cost=Sum(LINE_COST, default=ZERO),
            last_order=Max("order__date"),
        )
        .order_by("-cost", "name")
    )
    return [
        JobRow(
            job_id=r["order__job"],
            name=r["name"],
            customer=r["customer"],
            is_active=r["status"] == Job.Status.ACTIVE,
            orders=r["orders"],
            net=r["net"],
            returned_cost=r["returned_cost"],
            cost=r["cost"],
            last_order=r["last_order"],
        )
        for r in rows
    ]


# ---------------------------------------------------------------- reorder list


@dataclass(frozen=True)
class ReorderRow:
    variant: ProductVariant
    status: str  # "negative", "low" or "running_out"
    weeks_left: Decimal | None  # at the recent pace; None when nothing was used
    weekly_use: Decimal = ZERO  # average net units per week over the pace window


REORDER_PACE_WEEKS = 8
REORDER_MIN_WEEKS = 3
REORDER_STATUSES = ("negative", "low", "running_out")  # most urgent first


def reorder_list(today: date | None = None, product: Product | None = None) -> list[ReorderRow]:
    """Active colors to reorder, most urgent first. Always the last 8 weeks; no date filter.

    A color is ``negative`` below zero, ``low`` at or below its product's threshold, or
    ``running_out`` when its stock lasts under 3 weeks at its net use (sends minus returns)
    over the last 8 weeks. Only the most urgent status is given. ``product`` narrows the
    list to that product's colors.
    """
    today = today or timezone.localdate()
    window_start = today - timedelta(weeks=REORDER_PACE_WEEKS) + timedelta(days=1)
    variants = ProductVariant.objects.filter(is_active=True, product__is_active=True)
    if product is not None:
        variants = variants.filter(product=product)
    variants = variants.select_related("product").annotate(
        used=Sum(
            "order_lines__quantity",
            filter=Q(order_lines__order__date__range=(window_start, today)),
            default=0,
        )
    )

    rows = []
    for variant in variants:
        weekly_use = Decimal(variant.used) / REORDER_PACE_WEEKS
        weeks_left = (
            (Decimal(variant.quantity) / weekly_use).quantize(Decimal("0.1"))
            if weekly_use > 0
            else None
        )
        if variant.quantity < 0:
            status = "negative"
        elif variant.is_low:
            status = "low"
        elif weeks_left is not None and weeks_left < REORDER_MIN_WEEKS:
            status = "running_out"
        else:
            continue
        rows.append(
            ReorderRow(
                variant=variant,
                status=status,
                weeks_left=weeks_left,
                weekly_use=weekly_use.quantize(Decimal("0.1")),
            )
        )

    rows.sort(
        key=lambda r: (
            REORDER_STATUSES.index(r.status),
            r.variant.product.name.lower(),
            r.variant.color.lower(),
        )
    )
    return rows
