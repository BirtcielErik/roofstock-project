from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.inventory_list, name="list"),
    path("products/new/", views.product_create, name="product_create"),
    path("products/new/color/", views.product_color_row, name="product_color_row"),
    path("products/<int:pk>/edit/", views.product_edit, name="product_edit"),
    path("variants/search/", views.variant_search, name="variant_search"),
    path("receipts/", views.receipt_list, name="receipt_list"),
    path("receipts/new/", views.receipt_create, name="receipt_create"),
    path("receipts/new/line/", views.receipt_line, name="receipt_line"),
    path("receipts/<int:pk>/", views.receipt_detail, name="receipt_detail"),
    path("receipts/<int:pk>/edit/", views.receipt_edit, name="receipt_edit"),
]
