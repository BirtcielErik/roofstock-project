"""Test-only URLconf exposing a manager-guarded view."""

from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponse
from django.urls import include, path
from django.views import View

from accounts.permissions import ManagerRequiredMixin, manager_required


@manager_required
def manager_only_view(request):
    return HttpResponse("manager area")


class ManagerOnlyClassView(ManagerRequiredMixin, View):
    def get(self, request):
        return HttpResponse("manager area")


urlpatterns = [
    path("accounts/", include("django.contrib.auth.urls")),
    path("manager-only/", manager_only_view, name="manager-only"),
    path("manager-only-cbv/", ManagerOnlyClassView.as_view(), name="manager-only-cbv"),
    # Exempt from LoginRequiredMiddleware, so the guards' own anonymous handling is exercised.
    path("open/manager-only/", login_not_required(manager_only_view), name="open-manager-only"),
    path(
        "open/manager-only-cbv/",
        login_not_required(ManagerOnlyClassView.as_view()),
        name="open-manager-only-cbv",
    ),
]
