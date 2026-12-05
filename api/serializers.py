"""API serializers. Writes are handed to the stock services; nothing here changes stock."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.settings import api_settings

from accounts.models import User
from inventory.models import ProductVariant, SupplierReceipt
from inventory.services import create_receipt, update_receipt
from orders.models import Job, MaterialOrder, normalize_name
from orders.services import create_order, update_order


def service_errors(error: DjangoValidationError) -> serializers.ValidationError:
    """A stock service's ``ValidationError`` as a 400 with the same messages the web shows."""
    return serializers.ValidationError({api_settings.NON_FIELD_ERRORS_KEY: error.messages})


class MeSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="get_full_name", read_only=True)
    role_display = serializers.CharField(source="get_role_display", read_only=True)
    is_manager = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "name", "role", "role_display", "is_manager", "is_staff"]
        read_only_fields = fields


class JobSerializer(serializers.ModelSerializer):
    """Names are trimmed and must be unique ignoring case. Status changes only through the
    manager-only close/reopen actions."""

    created_by = serializers.CharField(read_only=True)

    class Meta:
        model = Job
        fields = ["id", "name", "customer", "status", "created_at", "created_by"]
        read_only_fields = ["status", "created_at"]

    def validate_name(self, value):
        name = normalize_name(value)
        if not name:
            raise serializers.ValidationError("This field may not be blank.")
        others = Job.objects.exclude(pk=getattr(self.instance, "pk", None))
        if others.filter(name__iexact=name).exists():
            raise serializers.ValidationError("A job with this name already exists.")
        return name

    def create(self, validated_data):
        return super().create({**validated_data, "created_by": self.context["request"].user})


class EditSerializer(serializers.Serializer):
    """One logged edit of an order or receipt: who, when, and what changed."""

    edited_by = serializers.CharField(read_only=True)
    edited_at = serializers.DateTimeField(read_only=True)
    changes = serializers.ListField(child=serializers.CharField(), read_only=True)


class ManagerOnlyFieldsMixin:
    """Drop the fields named in ``manager_only_fields`` unless the request is a manager's, so
    prices (supplier cost) never reach other employees, nested serializers included."""

    manager_only_fields = ()

    def get_fields(self):
        fields = super().get_fields()
        user = getattr(self.context.get("request"), "user", None)
        if not getattr(user, "is_manager", False):
            for name in self.manager_only_fields:
                fields.pop(name, None)
        return fields


class VariantSerializer(ManagerOnlyFieldsMixin, serializers.ModelSerializer):
    """One color of a product with its stock count."""

    name = serializers.CharField(source="__str__", read_only=True)
    product = serializers.IntegerField(source="product_id", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    unit = serializers.CharField(source="product.unit", read_only=True)
    low_stock_threshold = serializers.IntegerField(
        source="product.low_stock_threshold", read_only=True
    )
    price = serializers.DecimalField(
        source="product.price", max_digits=10, decimal_places=2, read_only=True
    )
    is_low = serializers.BooleanField(read_only=True)
    is_archived = serializers.BooleanField(read_only=True)

    manager_only_fields = ["price"]

    class Meta:
        model = ProductVariant
        fields = [
            "id", "name", "product", "product_name", "color", "swatch", "unit", "quantity",
            "low_stock_threshold", "is_low", "is_archived", "price",
        ]  # fmt: skip


class LineSerializer(serializers.Serializer):
    """One ``{variant, quantity}`` line. Archived colors are allowed, as on the web."""

    variant = serializers.PrimaryKeyRelatedField(
        queryset=ProductVariant.objects.select_related("product")
    )
    variant_name = serializers.CharField(source="variant", read_only=True)
    quantity = serializers.IntegerField()


class OrderLineSerializer(ManagerOnlyFieldsMixin, LineSerializer):
    """+ sends material to the job, − returns it. ``unit_price`` is the saved snapshot."""

    manager_only_fields = ["unit_price", "line_total"]

    unit_price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)


class OrderSerializer(serializers.ModelSerializer):
    """A material order for one active job. Writes take the full line set; on update every
    change is logged and shown in ``edits``."""

    job = serializers.PrimaryKeyRelatedField(queryset=Job.objects.all())
    job_name = serializers.CharField(source="job", read_only=True)
    created_by = serializers.CharField(read_only=True)
    lines = OrderLineSerializer(many=True)
    edits = EditSerializer(many=True, read_only=True)

    class Meta:
        model = MaterialOrder
        fields = ["id", "job", "job_name", "date", "created_by", "created_at", "lines", "edits"]
        read_only_fields = ["date", "created_at"]

    def validate_job(self, job):
        if not job.is_active:
            raise serializers.ValidationError(
                f"{job} is closed. Pick an active job, or ask a manager to reopen it."
            )
        return job

    def create(self, validated_data):
        try:
            result = create_order(
                job=validated_data["job"],
                created_by=self.context["request"].user,
                lines=_pairs(validated_data["lines"]),
            )
        except DjangoValidationError as error:
            raise service_errors(error) from error
        self.warnings = result.warnings
        return result.order

    def update(self, instance, validated_data):
        # PATCH may leave out lines or job; then the saved ones are kept.
        lines = validated_data.get("lines")
        try:
            result = update_order(
                instance,
                edited_by=self.context["request"].user,
                job=validated_data.get("job"),
                lines=_pairs(lines) if lines is not None else _saved_pairs(instance),
            )
        except DjangoValidationError as error:
            raise service_errors(error) from error
        self.warnings = result.warnings
        return result.order


class ReceiptSerializer(serializers.ModelSerializer):
    """+ adds stock, − removes it. Opening-balance receipts come only from product setup."""

    received_by = serializers.CharField(read_only=True)
    lines = LineSerializer(many=True)
    edits = EditSerializer(many=True, read_only=True)

    class Meta:
        model = SupplierReceipt
        fields = [
            "id", "date", "type", "supplier", "reference", "notes",
            "received_by", "created_at", "lines", "edits",
        ]  # fmt: skip
        read_only_fields = ["created_at"]
        extra_kwargs = {"date": {"required": False}}

    def validate_type(self, value):
        """As on the web: new receipts are deliveries or stock counts; an opening balance stays
        one when edited."""
        opening = SupplierReceipt.Type.OPENING_BALANCE
        was_opening = self.instance is not None and self.instance.type == opening
        if was_opening and value != opening:
            raise serializers.ValidationError("An opening balance receipt keeps its type.")
        if value == opening and not was_opening:
            raise serializers.ValidationError(
                "Opening balances are created by adding colors to a product."
            )
        return value

    def create(self, validated_data):
        lines = validated_data.pop("lines")
        try:
            result = create_receipt(
                received_by=self.context["request"].user, lines=_pairs(lines), **validated_data
            )
        except DjangoValidationError as error:
            raise service_errors(error) from error
        self.warnings = result.warnings
        return result.receipt

    def update(self, instance, validated_data):
        # PATCH may leave out lines; then the saved set is kept as it is.
        lines = validated_data.pop("lines", None)
        pairs = _pairs(lines) if lines is not None else _saved_pairs(instance)
        try:
            result = update_receipt(
                instance, edited_by=self.context["request"].user, lines=pairs, **validated_data
            )
        except DjangoValidationError as error:
            raise service_errors(error) from error
        self.warnings = result.warnings
        return result.receipt


def _saved_pairs(record):
    lines = record.lines.select_related("variant__product")
    return [(line.variant, line.quantity) for line in lines]


def _pairs(lines):
    return [(line["variant"], line["quantity"]) for line in lines]
