from decimal import Decimal
from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=150)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} (Rs. {self.price})"


class Bill(models.Model):
    PAYMENT_CHOICES = [
        ("UPI", "UPI"),
        ("Cash", "Cash"),
        ("Card", "Card"),
    ]

    created_at = models.DateTimeField(auto_now_add=True)
    customer_name = models.CharField(max_length=120, blank=True)
    payment_mode = models.CharField(max_length=20, choices=PAYMENT_CHOICES, default="UPI")
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    total_gst = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    grand_total = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))

    @property
    def formatted_invoice_no(self):
        year_start = self.created_at.year if self.created_at.month >= 4 else self.created_at.year - 1
        fy = f"{str(year_start)[-2:]}-{str(year_start + 1)[-2:]}"
        return f"FN/{fy}/{self.id:03d}"

    def __str__(self):
        return f"{self.formatted_invoice_no} - Rs. {self.grand_total}"


class BillItem(models.Model):
    bill = models.ForeignKey(Bill, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    product_name = models.CharField(max_length=150)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    quantity = models.PositiveIntegerField(default=1)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.product_name} x {self.quantity}"