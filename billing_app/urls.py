from django.urls import path
from . import views

urlpatterns = [
    path("", views.pos_view, name="pos"),
    path("receipt/<int:bill_id>/", views.receipt_view, name="receipt"),
    path('reports/', views.sales_report_view, name='sales_report'),
    path("reports/export/", views.export_sales_csv, name="export_sales_csv"),
]