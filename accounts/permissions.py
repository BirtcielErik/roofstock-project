"""Role-based access guards shared by every app."""

from functools import wraps

from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


class ManagerRequiredMixin(UserPassesTestMixin):
    """Class-based twin of ``manager_required``: login redirect if anonymous, else 403."""

    def test_func(self):
        user = self.request.user
        return user.is_authenticated and user.is_manager


def manager_required(view_func):
    """Let managers through; send anonymous users to login; 403 for everyone else."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_manager:
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapper
