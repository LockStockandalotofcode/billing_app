from django.contrib import admin
from .models import Bill, BillItem, Product


class BillItemInline(admin.TabularInline):
    model = BillItem
    extra = 0
    readonly_fields = ("product_name", "unit_price", "gst_rate", "quantity", "line_total")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "price", "gst_rate", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name",)


@admin.register(Bill)
class BillAdmin(admin.ModelAdmin):
    # list_display = ("id", "customer_name", "created_at", "subtotal", "total_gst", "grand_total")
    list_display = ("formatted_invoice_no", "customer_name", "payment_mode", "created_at", "subtotal", "total_gst", "grand_total")
    inlines = [BillItemInline]