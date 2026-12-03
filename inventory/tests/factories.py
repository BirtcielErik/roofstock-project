"""Test-only factories. The demo data for `seed` is built separately in core."""

from decimal import Decimal

import factory

from inventory.models import Product, ProductVariant


class ProductFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Product

    name = factory.Sequence(lambda n: f"Product {n}")
    unit = Product.Unit.BUNDLE
    price = Decimal("42.50")


class ProductVariantFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ProductVariant

    product = factory.SubFactory(ProductFactory)
    color = factory.Sequence(lambda n: f"Color {n}")
    swatch = "#3a3a3a"
    quantity = 20
