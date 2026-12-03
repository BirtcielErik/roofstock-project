from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError

from inventory.models import Product, ProductVariant
from inventory.tests.factories import ProductFactory, ProductVariantFactory

pytestmark = pytest.mark.django_db


def test_product_defaults_and_unit_choices():
    product = Product.objects.create(name='Pipe Boot 3"', unit="each", price=Decimal("14.00"))

    assert product.low_stock_threshold == 10
    assert product.is_active is True
    assert [value for value, _ in Product.Unit.choices] == [
        "bundle",
        "roll",
        "box",
        "piece",
        "each",
    ]


def test_variant_defaults_and_single_color_label():
    product = ProductFactory(name="Cobra Ridge Vent")
    variant = ProductVariant.objects.create(product=product)

    assert (variant.color, variant.quantity, variant.is_active) == ("", 0, True)
    assert str(variant) == "Cobra Ridge Vent"


def test_colored_variant_label():
    variant = ProductVariantFactory(product__name="Drip Edge", color="Brown")

    assert str(variant) == "Drip Edge — Brown"


def test_swatch_must_be_a_hex_color():
    variant = ProductVariantFactory.build(product=ProductFactory(), swatch="red")

    with pytest.raises(ValidationError) as excinfo:
        variant.full_clean()
    assert "swatch" in excinfo.value.message_dict


def test_variant_quantity_may_be_negative():
    variant = ProductVariantFactory(quantity=-4)
    variant.refresh_from_db()

    assert variant.quantity == -4


def test_color_is_unique_per_product():
    variant = ProductVariantFactory(color="Charcoal")

    ProductVariantFactory(color="Charcoal")  # same color on another product is fine
    with pytest.raises(IntegrityError):
        ProductVariantFactory(product=variant.product, color="Charcoal")


def test_product_with_variants_cannot_be_deleted():
    variant = ProductVariantFactory()

    with pytest.raises(ProtectedError):
        variant.product.delete()


@pytest.mark.parametrize(("quantity", "low"), [(11, False), (10, True), (0, True), (-3, True)])
def test_is_low_at_or_below_threshold(quantity, low):
    variant = ProductVariantFactory(quantity=quantity, product__low_stock_threshold=10)

    assert variant.is_low is low
