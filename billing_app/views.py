import uuid
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from .models import Bill, BillItem, Product
import csv
from django.http import HttpResponse

CART_SESSION_KEY = "pos_cart"
SHOW_GST_ON_RECEIPT = True  # Set to False to hide GST rows/badges on printed bills
STORE_NAME = "Store name to be added"
STORE_SUBTITLE = "Jind, Haryana | GSTIN: __"

def _get_cart(request):
    cart = request.session.get(CART_SESSION_KEY, {})
    if not isinstance(cart, dict):
        return {"products": {}, "custom": []}
    if "products" not in cart or "custom" not in cart:
        return {"products": dict(cart), "custom": []}
    return cart

def _save_cart(request, cart):
    request.session[CART_SESSION_KEY] = cart
    request.session.modified = True

def _parse_decimal(raw_value, default=Decimal("0.00")):
    try:
        return Decimal(str(raw_value).strip())
    except (InvalidOperation, ValueError, TypeError):
        return default

def pos_view(request):
    query = request.GET.get("q", "").strip()
    products = Product.objects.filter(is_active=True).order_by("name")
    if query:
        products = products.filter(name__icontains=query)

    if request.method == "POST":
        action = request.POST.get("action")
        cart = _get_cart(request)

        if action == "add":
            product_id = str(request.POST.get("product_id", ""))
            if Product.objects.filter(id=product_id, is_active=True).exists():
                products_cart = cart["products"]
                products_cart[product_id] = int(products_cart.get(product_id, 0)) + 1
                _save_cart(request, cart)

        elif action == "update_qty":
            product_id = str(request.POST.get("product_id", ""))
            try:
                qty = int(request.POST.get("quantity", 1))
            except ValueError:
                qty = 1
            products_cart = cart["products"]
            if product_id in products_cart:
                if qty <= 0:
                    del products_cart[product_id]
                else:
                    products_cart[product_id] = qty
                _save_cart(request, cart)

        elif action == "remove":
            product_id = str(request.POST.get("product_id", ""))
            products_cart = cart["products"]
            if product_id in products_cart:
                del products_cart[product_id]
                _save_cart(request, cart)

        elif action == "clear":
            _save_cart(request, {"products": {}, "custom": []})

        elif action == "add_custom":
            name = request.POST.get("custom_name", "").strip()
            unit_price = _parse_decimal(request.POST.get("custom_price"), Decimal("0.00")).quantize(Decimal("0.01"))
            gst_rate = _parse_decimal(request.POST.get("custom_gst"), Decimal("0.00")).quantize(Decimal("0.01"))
            try:
                qty = int(request.POST.get("custom_qty", 1))
            except ValueError:
                qty = 1

            if name and unit_price > Decimal("0.00") and qty > 0 and gst_rate >= Decimal("0.00"):
                cart["custom"].append(
                    {
                        "id": uuid.uuid4().hex[:8],
                        "name": name,
                        "price": str(unit_price),
                        "gst_rate": str(gst_rate),
                        "quantity": qty,
                    }
                )
                _save_cart(request, cart)

        elif action == "remove_custom":
            custom_id = request.POST.get("custom_id", "")
            cart["custom"] = [c for c in cart["custom"] if c.get("id") != custom_id]
            _save_cart(request, cart)

        elif action == "checkout":
            customer_name = request.POST.get("customer_name", "").strip()
            payment_mode = request.POST.get("payment_mode", "UPI").strip() or "UPI"
            bill = _create_bill_from_cart(cart, customer_name, payment_mode)
            if bill:
                _save_cart(request, {"products": {}, "custom": []})
                return redirect("receipt", bill_id=bill.id)

        return redirect("pos")

    cart = _get_cart(request)
    products_cart = cart["products"]
    custom_cart = cart["custom"]

    product_map = {str(p.id): p for p in Product.objects.filter(id__in=products_cart.keys())}
    cart_items = []
    subtotal = Decimal("0.00")
    total_gst = Decimal("0.00")

    for pid, qty in list(products_cart.items()):
        product = product_map.get(str(pid))
        if not product or int(qty) <= 0:
            del products_cart[pid]
            continue
        quantity = int(qty)
        line_base = (product.price * quantity).quantize(Decimal("0.01"))
        line_gst = ((line_base * product.gst_rate) / Decimal("100")).quantize(Decimal("0.01"))
        line_total = (line_base + line_gst).quantize(Decimal("0.01"))
        subtotal += line_base
        total_gst += line_gst
        cart_items.append(
            {
                "kind": "product",
                "product_id": product.id,
                "name": product.name,
                "quantity": quantity,
                "line_base": line_base,
                "line_gst": line_gst,
                "line_total": line_total,
            }
        )

    valid_custom = []
    for item in custom_cart:
        qty = int(item.get("quantity", 0))
        price = _parse_decimal(item.get("price"), Decimal("0.00"))
        gst = _parse_decimal(item.get("gst_rate"), Decimal("0.00"))
        if item.get("name") and price > Decimal("0.00") and qty > 0:
            line_base = (price * qty).quantize(Decimal("0.01"))
            line_gst = ((line_base * gst) / Decimal("100")).quantize(Decimal("0.01"))
            line_total = (line_base + line_gst).quantize(Decimal("0.01"))
            subtotal += line_base
            total_gst += line_gst
            valid_custom.append(item)
            gst_label = f" @ {gst.normalize()}% GST" if gst > Decimal("0.00") else ""
            cart_items.append(
                {
                    "kind": "custom",
                    "custom_id": item["id"],
                    "name": f"{item['name']} (Manual{gst_label})",
                    "quantity": qty,
                    "line_total": line_total,
                }
            )
    cart["custom"] = valid_custom

    
    _save_cart(request, cart)
    grand_total = (subtotal + total_gst).quantize(Decimal("0.01"))

    return render(
        request,
        "billing_app/pos.html",
        {
            "products": products,
            "query": query,
            "cart_items": cart_items,
            "subtotal": subtotal.quantize(Decimal("0.01")),
            "total_gst": total_gst.quantize(Decimal("0.01")),
            "grand_total": grand_total,
        },
    )

@transaction.atomic
def _create_bill_from_cart(cart, customer_name, payment_mode="UPI"):
    product_cart = cart.get("products", {})
    custom_cart = cart.get("custom", [])
    if not product_cart and not custom_cart:
        return None
    product_map = {str(p.id): p for p in Product.objects.filter(id__in=product_cart.keys())}
    bill = Bill.objects.create(customer_name=customer_name, payment_mode=payment_mode)

    subtotal = Decimal("0.00")
    total_gst = Decimal("0.00")
    created_any = False

    for pid, qty in product_cart.items():
        product = product_map.get(str(pid))
        quantity = int(qty)
        if not product or quantity <= 0:
            continue
        line_base = (product.price * quantity).quantize(Decimal("0.01"))
        line_gst = ((line_base * product.gst_rate) / Decimal("100")).quantize(Decimal("0.01"))
        line_total = (line_base + line_gst).quantize(Decimal("0.01"))

        BillItem.objects.create(
            bill=bill,
            product=product,
            product_name=product.name,
            unit_price=product.price,
            gst_rate=product.gst_rate,
            quantity=quantity,
            line_total=line_total,
        )
        subtotal += line_base
        total_gst += line_gst
        created_any = True

    for item in custom_cart:
        name = str(item.get("name", "")).strip()
        price = _parse_decimal(item.get("price"), Decimal("0.00")).quantize(Decimal("0.01"))
        gst = _parse_decimal(item.get("gst_rate"), Decimal("0.00")).quantize(Decimal("0.01"))
        quantity = int(item.get("quantity", 0))
        if not name or price <= Decimal("0.00") or quantity <= 0:
            continue
        line_base = (price * quantity).quantize(Decimal("0.01"))
        line_gst = ((line_base * gst) / Decimal("100")).quantize(Decimal("0.01"))
        line_total = (line_base + line_gst).quantize(Decimal("0.01"))

        BillItem.objects.create(
            bill=bill,
            product=None,
            product_name=name,
            unit_price=price,
            gst_rate=gst,
            quantity=quantity,
            line_total=line_total,
        )
        subtotal += line_base
        total_gst += line_gst
        created_any = True

    if not created_any:
        bill.delete()
        return None

    bill.subtotal = subtotal.quantize(Decimal("0.01"))
    bill.total_gst = total_gst.quantize(Decimal("0.01"))
    bill.grand_total = (subtotal + total_gst).quantize(Decimal("0.01"))
    bill.save()
    return bill

def receipt_view(request, bill_id):
    bill = get_object_or_404(Bill.objects.prefetch_related("items"), id=bill_id)
    receipt_items = []
    total_qty = 0
    tax_groups = {}

    for item in bill.items.all():
        line_base = (item.unit_price * item.quantity).quantize(Decimal("0.01"))
        item_gst_amount = ((line_base * item.gst_rate) / Decimal("100")).quantize(Decimal("0.01"))
        total_qty += item.quantity

        if item.gst_rate > Decimal("0.00"):
            half_rate = (item.gst_rate / Decimal("2")).normalize()
            half_tax = (item_gst_amount / Decimal("2")).quantize(Decimal("0.01"))
            key = str(half_rate)
            if key not in tax_groups:
                tax_groups[key] = {"half_rate": key, "cgst": Decimal("0.00"), "sgst": Decimal("0.00")}
            tax_groups[key]["cgst"] += half_tax
            tax_groups[key]["sgst"] += (item_gst_amount - half_tax)

        receipt_items.append(
            {
                "item": item,
                "line_base": line_base,
                "gst_amount": item_gst_amount,
            }
        )

    return render(
        request,
        "billing_app/receipt.html",
        {
            "bill": bill,
            "receipt_items": receipt_items,
            "total_qty": total_qty,
            "tax_groups": list(tax_groups.values()),
            "show_gst": SHOW_GST_ON_RECEIPT,
            "store_name": STORE_NAME,
            "store_subtitle": STORE_SUBTITLE,
        },
    )

def sales_report_view(request):
    start_date = request.GET.get("start_date", "")
    end_date = request.GET.get("end_date", "")

    bills = Bill.objects.order_by("-created_at")
    if start_date:
        bills = bills.filter(created_at__date__gte=start_date)
    if end_date:
        bills = bills.filter(created_at__date__lte=end_date)

    summary = bills.aggregate(
        total_revenue=Sum("grand_total"),
        total_bills=Count("id"),
        total_gst=Sum("total_gst"),
    )
    total_bills = summary["total_bills"] or 0
    total_revenue = (summary["total_revenue"] or Decimal("0.00")).quantize(Decimal("0.01"))
    avg_bill = (total_revenue / total_bills).quantize(Decimal("0.01")) if total_bills > 0 else Decimal("0.00")

    raw_top_items = (
        BillItem.objects.filter(bill__in=bills)
        .values("product_name")
        .annotate(units_sold=Sum("quantity"), item_revenue=Sum("line_total"))
        .order_by("-units_sold")[:10]
    )

    top_items = [
        {
            "product_name": row["product_name"],
            "units_sold": int(row["units_sold"] or 0),
            "item_revenue": (row["item_revenue"] or Decimal("0.00")).quantize(Decimal("0.01")),
        }
        for row in raw_top_items
    ]

    return render(
        request,
        "billing_app/sales_report.html",
        {
            "bills": bills[:50],
            "start_date": start_date,
            "end_date": end_date,
            "total_revenue": (summary["total_revenue"] or Decimal("0.00")).quantize(Decimal("0.01")),
            "total_bills": summary["total_bills"] or 0,
            "total_gst": (summary["total_gst"] or Decimal("0.00")).quantize(Decimal("0.01")),
            "top_items": top_items,
            "today": timezone.localdate().isoformat(),
            "avg_bill": avg_bill,
        },
    )

def export_sales_csv(request):
    start_date = request.GET.get("start_date", "").strip()
    end_date = request.GET.get("end_date", "").strip()

    bills = Bill.objects.order_by("-created_at")
    if start_date:
        bills = bills.filter(created_at__date__gte=start_date)
    if end_date:
        bills = bills.filter(created_at__date__lte=end_date)

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="sales_report.csv"'

    writer = csv.writer(response)
    writer.writerow(["formatted_invoice_no", "Date & Time", "payment_mode", "Customer Name", "Subtotal", "Total GST", "Grand Total",  ])

    for b in bills:
        writer.writerow([
            b.formatted_invoice_no,
            timezone.localtime(b.created_at).strftime("%Y-%m-%d %H:%M"),
            b.payment_mode,
            b.customer_name,
            f"{b.subtotal:.2f}",
            f"{b.total_gst:.2f}",
            f"{b.grand_total:.2f}",
        ])

    return response