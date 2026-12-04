from django import forms

from .models import Job, normalize_name


class JobForm(forms.ModelForm):
    """Names are normalized before the uniqueness check, so " Smith  Roof " matches "smith roof"."""

    def clean_name(self):
        name = normalize_name(self.cleaned_data["name"])
        # Checked here so the error shows under the field; the database constraint backs it up.
        duplicates = Job.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError("A job with this name already exists.")
        return name

    class Meta:
        model = Job
        fields = ["name", "customer"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "input w-full", "autofocus": True}),
            "customer": forms.TextInput(attrs={"class": "input w-full"}),
        }
