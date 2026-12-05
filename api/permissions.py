from rest_framework.permissions import BasePermission


class IsManager(BasePermission):
    """API twin of ``accounts.permissions.manager_required``: 403 for non-managers."""

    message = "Only managers can do this."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_manager)
