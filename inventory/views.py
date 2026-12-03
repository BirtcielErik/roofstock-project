from django.shortcuts import render


def inventory_list(request):
    # Placeholder until Phase 2 adds products and variants.
    return render(request, "inventory/list.html")
