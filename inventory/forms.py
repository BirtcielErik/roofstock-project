from django import forms

from .models import ProductVariant, SupplierReceipt

# A receipt this long is almost certainly a mistake (or an abusive request).
MAX_LINES = 100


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
