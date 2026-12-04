from django import forms
from django.core.exceptions import NON_FIELD_ERRORS

from .models import Product, ProductVariant, SupplierReceipt
from .swatches import SWATCHES, swatch_for

# A receipt this long is almost certainly a mistake (or an abusive request).
MAX_LINES = 100
MAX_COLORS = 100


class ProductForm(forms.ModelForm):
    """Product header. The Active box (archive / restore) appears only once the product exists."""

    class Meta:
        model = Product
        fields = ["name", "unit", "price", "low_stock_threshold", "is_active"]
        labels = {"price": "Price / unit", "low_stock_threshold": "Low-stock threshold"}
        widgets = {
            "name": forms.TextInput(attrs={"class": "input w-full"}),
            "unit": forms.Select(attrs={"class": "select"}),
            "price": forms.NumberInput(attrs={"class": "input", "step": "0.01", "min": "0"}),
            "low_stock_threshold": forms.NumberInput(attrs={"class": "input", "min": "0"}),
            "is_active": forms.CheckboxInput(attrs={"class": "checkbox"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            del self.fields["is_active"]

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price is not None and price < 0:
            raise forms.ValidationError("Price can't be negative.")
        return price


class VariantForm(forms.ModelForm):
    """One color of a product. Starting quantity exists only on new colors: an existing color's
    stock changes only through receipts and orders. The model's ``quantity`` is not editable,
    so it can't reach this form."""

    quantity = forms.IntegerField(
        label="Starting qty",
        required=False,
        min_value=0,
        error_messages={"invalid": "Enter a whole number.", "min_value": "Can't be negative."},
        widget=forms.NumberInput(attrs={"class": "input input-sm w-24", "min": "0", "step": "1"}),
    )

    class Meta:
        model = ProductVariant
        fields = ["color", "swatch", "is_active"]
        widgets = {
            "color": forms.TextInput(
                attrs={
                    "class": "input input-sm w-full",
                    "placeholder": "Blank = single color",
                    "data-color-name": "",
                }
            ),
            "is_active": forms.CheckboxInput(attrs={"class": "checkbox checkbox-sm"}),
        }
        error_messages = {
            NON_FIELD_ERRORS: {"unique_together": "This product already has a color by that name."}
        }

    # Picked by name from the preset palette, so a color looks the same on every product.
    swatch = forms.ChoiceField(
        required=False,
        widget=forms.Select(attrs={"class": "select select-sm w-44", "data-swatch-select": ""}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            del self.fields["quantity"]
        else:
            del self.fields["is_active"]  # new colors start active

        choices = [("", "— No swatch —"), *((hex_, name) for name, hex_ in SWATCHES.items())]
        current = (self.instance.swatch or "").lower()
        if current and current not in SWATCHES.values():
            # A saved swatch from outside the palette stays selectable, so it isn't lost.
            choices.insert(1, (current, f"Custom ({current})"))
        self.fields["swatch"].choices = choices
        self.initial["swatch"] = current

    def clean(self):
        cleaned = super().clean()
        # Typing a preset name ("Weathered Wood") without picking a swatch uses that preset.
        if not cleaned.get("swatch") and cleaned.get("color"):
            cleaned["swatch"] = swatch_for(cleaned["color"])
        return cleaned

    @property
    def is_new(self):
        return not self.instance.pk


VariantFormSet = forms.inlineformset_factory(
    Product,
    ProductVariant,
    form=VariantForm,
    extra=1,
    can_delete=False,  # colors are archived, never deleted
    max_num=MAX_COLORS,
    validate_max=True,
    absolute_max=MAX_COLORS,
)


class ReceiptForm(forms.ModelForm):
    """Receipt header. "Opening balance" is reserved for new colors (Phase 4), not picked here;
    an existing opening balance keeps that type when edited."""

    type = forms.ChoiceField(
        choices=[
            (SupplierReceipt.Type.DELIVERY, SupplierReceipt.Type.DELIVERY.label),
            (SupplierReceipt.Type.STOCK_COUNT, SupplierReceipt.Type.STOCK_COUNT.label),
        ],
        initial=SupplierReceipt.Type.DELIVERY,
    )

    class Meta:
        model = SupplierReceipt
        fields = ["date", "type", "supplier", "reference", "notes"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date", "class": "input"}, format="%Y-%m-%d"),
            "supplier": forms.TextInput(attrs={"class": "input", "placeholder": "e.g. ABC Supply"}),
            "reference": forms.TextInput(attrs={"class": "input", "placeholder": "Invoice #"}),
            "notes": forms.Textarea(attrs={"rows": 2, "class": "textarea w-full"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["type"].widget.attrs["class"] = "select"
        if self.instance.type == SupplierReceipt.Type.OPENING_BALANCE and self.instance.pk:
            opening = SupplierReceipt.Type.OPENING_BALANCE
            self.fields["type"].choices = [(opening, opening.label)]


class LineForm(forms.Form):
    """One line of a receipt: a color (picked by type-ahead) and a non-zero whole quantity."""

    variant = forms.ModelChoiceField(
        queryset=ProductVariant.objects.select_related("product"),
        widget=forms.HiddenInput,
        error_messages={
            "required": "Choose a product.",
            "invalid_choice": "Choose a product from the list.",
        },
    )
    quantity = forms.IntegerField(
        error_messages={"required": "Enter a quantity.", "invalid": "Enter a whole number."},
        widget=forms.NumberInput(
            attrs={"class": "input input-sm w-24", "step": "1", "data-line-qty": ""}
        ),
    )

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity == 0:
            raise forms.ValidationError("Quantity can't be zero.")
        return quantity

    @property
    def selected_variant(self):
        """The chosen color, for drawing the row (label, on hand, price): the posted one after a
        POST, the saved line's when an edit page first opens."""
        if self.is_bound:
            return getattr(self, "cleaned_data", {}).get("variant")
        return self.initial.get("variant")


class BaseLineFormSet(forms.BaseFormSet):
    def get_form_kwargs(self, index):
        # Every row may be left blank, saved lines of an edit included: a row removed in the
        # browser leaves a gap that is skipped, not an error.
        return {**super().get_form_kwargs(index), "empty_permitted": True}

    def clean(self):
        if any(self.errors):
            return
        seen = set()
        for form in self.forms:
            variant = form.cleaned_data.get("variant")
            if variant is None:
                continue
            if variant.pk in seen:
                form.add_error("variant", "This color is already on another line.")
            seen.add(variant.pk)

    def lines(self):
        """Filled-in rows as ``(variant, quantity)`` pairs; blank rows are skipped."""
        return [
            (form.cleaned_data["variant"], form.cleaned_data["quantity"])
            for form in self.forms
            if form.cleaned_data
        ]


LineFormSet = forms.formset_factory(
    LineForm,
    formset=BaseLineFormSet,
    extra=1,
    max_num=MAX_LINES,
    validate_max=True,
    absolute_max=MAX_LINES,
)
