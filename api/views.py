"""API viewsets. Every write goes through the stock services, as the web does."""

from django.db.models import F
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from inventory.models import ProductVariant, SupplierReceipt
from orders.models import Job, MaterialOrder

from .permissions import IsManager
from .serializers import (
    JobSerializer,
    MeSerializer,
    OrderSerializer,
    ReceiptSerializer,
    VariantSerializer,
)

TRUE = {"1", "true", "yes", "on"}
WARNINGS_NOTE = (
    " The response is the saved record plus `warnings`: non-blocking notes such as stock "
    "left below zero."
)


def flag(name, description):
    return OpenApiParameter(name, OpenApiTypes.BOOL, description=description)


class MeView(APIView):
    """The signed-in user and their role, so the app can show only what the role allows."""

    @extend_schema(responses=MeSerializer)
    def get(self, request):
        return Response(MeSerializer(request.user).data)


class WarningsOnWriteMixin(mixins.CreateModelMixin, mixins.UpdateModelMixin):
    """Create and update (PUT/PATCH) through the serializer's stock service, answering with
    the saved record plus the service's non-blocking ``warnings``. No delete."""

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        return self._save(serializer, status.HTTP_201_CREATED)

    def update(self, request, *args, partial=False, **kwargs):
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=partial)
        return self._save(serializer, status.HTTP_200_OK)

    def _save(self, serializer, code):
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({**serializer.data, "warnings": serializer.warnings}, status=code)


@extend_schema_view(
    list=extend_schema(
        parameters=[
            flag("low", "Only colors at or below their product's threshold (negative included)."),
            flag("include_archived", "Include archived colors (still usable on orders)."),
        ]
    )
)
class VariantViewSet(viewsets.ReadOnlyModelViewSet):
    """Every product color with its stock, for any employee. Search covers product name and
    color. ``price`` is included for managers only."""

    serializer_class = VariantSerializer
    search_fields = ["product__name", "color"]
    ordering_fields = ["product__name", "color", "quantity"]
    ordering = ["product__name", "color"]

    def get_queryset(self):
        variants = ProductVariant.objects.select_related("product")
        params = self.request.query_params
        if params.get("include_archived") not in TRUE:
            variants = variants.filter(is_active=True, product__is_active=True)
        if params.get("low") in TRUE:
            variants = variants.filter(quantity__lte=F("product__low_stock_threshold"))
        return variants


@extend_schema_view(
    list=extend_schema(
        parameters=[OpenApiParameter("status", enum=Job.Status.values, description="Filter.")]
    )
)
class JobViewSet(mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.ReadOnlyModelViewSet):
    """Jobs for any employee; managers close and reopen them. Jobs are never deleted."""

    serializer_class = JobSerializer
    search_fields = ["name", "customer"]
    ordering_fields = ["name", "customer", "created_at", "status"]
    ordering = ["name"]

    def get_queryset(self):
        jobs = Job.objects.select_related("created_by")
        if self.request.query_params.get("status") in Job.Status.values:
            jobs = jobs.filter(status=self.request.query_params["status"])
        return jobs

    @extend_schema(request=None, responses=JobSerializer)
    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsManager])
    def close(self, request, pk=None):
        """Close the job: it leaves the order picker. Managers only."""
        return self._set_status(Job.Status.CLOSED)

    @extend_schema(request=None, responses=JobSerializer)
    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsManager])
    def reopen(self, request, pk=None):
        """Reopen the job so orders can be saved against it again. Managers only."""
        return self._set_status(Job.Status.ACTIVE)

    def _set_status(self, status_):
        job = self.get_object()
        job.status = status_
        job.save(update_fields=["status"])
        return Response(self.get_serializer(job).data)


@extend_schema_view(
    list=extend_schema(parameters=[OpenApiParameter("job", int, description="Only this job.")]),
    create=extend_schema(description="Send (+) or return (−) material for an active job."
                         + WARNINGS_NOTE),
    update=extend_schema(description="Replace the job and full line set; stock moves by the "
                         "difference and the edit is logged." + WARNINGS_NOTE),
    partial_update=extend_schema(description="As PUT; fields left out are kept."
                                 + WARNINGS_NOTE),
)  # fmt: skip
class OrderViewSet(WarningsOnWriteMixin, viewsets.ReadOnlyModelViewSet):
    """Material orders for any employee: + sends material to the job, − returns it. Price
    fields are included for managers only. Orders are never deleted."""

    serializer_class = OrderSerializer
    search_fields = ["job__name", "job__customer"]
    ordering_fields = ["date", "created_at"]
    ordering = ["-date", "-pk"]

    def get_queryset(self):
        orders = MaterialOrder.objects.select_related("job", "created_by").prefetch_related(
            "lines__variant__product", "edits__edited_by"
        )
        if (job := self.request.query_params.get("job", "")).isdigit():
            orders = orders.filter(job_id=job)
        return orders


@extend_schema_view(
    create=extend_schema(description="Record incoming stock: + adds, − removes."
                         + WARNINGS_NOTE),
    update=extend_schema(description="Replace the header and full line set; stock moves by "
                         "the difference and the edit is logged." + WARNINGS_NOTE),
    partial_update=extend_schema(description="As PUT; fields left out are kept."
                                 + WARNINGS_NOTE),
)  # fmt: skip
class ReceiptViewSet(WarningsOnWriteMixin, viewsets.ReadOnlyModelViewSet):
    """Supplier receipts, managers only. Receipts are never deleted."""

    permission_classes = [IsAuthenticated, IsManager]
    serializer_class = ReceiptSerializer
    search_fields = ["supplier", "reference", "notes"]
    ordering_fields = ["date", "created_at"]
    ordering = ["-date", "-pk"]
    queryset = SupplierReceipt.objects.select_related("received_by").prefetch_related(
        "lines__variant__product", "edits__edited_by"
    )
