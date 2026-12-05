from django.urls import path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from . import views

app_name = "api"

router = DefaultRouter()
router.register("variants", views.VariantViewSet, basename="variant")
router.register("jobs", views.JobViewSet, basename="job")
router.register("orders", views.OrderViewSet, basename="order")
router.register("receipts", views.ReceiptViewSet, basename="receipt")

urlpatterns = [
    path("auth/token/", obtain_auth_token, name="token"),
    path("me/", views.MeView.as_view(), name="me"),
    *router.urls,
]
# DRF views opt out of LoginRequiredMiddleware themselves: the API authenticates with token or
# session (settings.REST_FRAMEWORK) and answers 401 instead of redirecting to the login page.
