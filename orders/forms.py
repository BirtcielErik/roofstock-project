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


class OrderForm(forms.Form):
    """Order header: the job, picked by type-ahead into a hidden field. Lines use the receipt
    ``LineFormSet``."""

    job = forms.ModelChoiceField(
        queryset=Job.objects.all(),
        widget=forms.HiddenInput,
        error_messages={
            "required": "Choose a job.",
            "invalid_choice": "Choose a job from the list.",
        },
    )

    def clean_job(self):
        job = self.cleaned_data["job"]
        if not job.is_active:
            raise forms.ValidationError(
                f"{job} is closed. Pick an active job, or ask a manager to reopen it."
            )
        return job

    @property
    def selected_job(self):
        """The job to show as picked: the posted one (even if closed, so the error makes sense),
        or the saved order's job when an edit page first opens."""
        if self.is_bound:
            try:
                return self.fields["job"].clean(self.data.get("job"))
            except forms.ValidationError:
                return None
        return self.initial.get("job")
