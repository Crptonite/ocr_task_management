"""Delivery orders (shipping documents) for matched supplier invoices.

Owner: Lucas. Only an invoice whose 2-way match is `matched` can ship. Fees come from the
`shipping` section of app/ai/prompts.yaml; goods shipped from Vietnam get a bilingual
Vietnamese / English document with a VND column next to the invoice currency.
"""
from datetime import date, timedelta

from app.ai import config
from app.services import vietnamese
from app.services.pdf_fonts import unicode_pdf


def _origin(supplier: str) -> dict:
    cfg = config.section("shipping")
    return cfg.get("origins", {}).get(supplier) or cfg.get("default_origin", {"country": "SG", "port_en": "Supplier"})


def _to_vnd(amount: float, currency: str) -> float | None:
    cfg = config.section("shipping")
    usd = {"USD": amount, "SGD": amount / cfg.get("sgd_per_usd", 1.34)}.get(currency)
    return None if usd is None else round(usd * cfg.get("vnd_per_usd", 25400), -3)


def compute_fees(goods_value: float, country: str) -> list[dict]:
    table = config.section("shipping").get("fees", {})
    fees = []
    for rule in table.get(country) or table.get("SG", []):
        amount = rule.get("flat", 0) + goods_value * rule.get("rate", 0)
        amount = round(max(amount, rule.get("min", 0)), 2)
        fees.append({"en": rule["en"], "vi": rule.get("vi"), "amount": amount})
    return fees


def build(invoice: dict, existing: list[dict], today: date | None = None) -> dict:
    """The delivery order for a matched invoice (from routers.invoices.list_invoices)."""
    origin = _origin(invoice["supplier"])
    issued = today or date.today()
    goods = round(sum(l["qty"] * l["unit_price"] for l in invoice["lines"]), 2)
    fees = compute_fees(goods, origin.get("country", "SG"))
    total = round(sum(f["amount"] for f in fees), 2)
    n = max((int(d["do_number"].rsplit("-", 1)[-1]) for d in existing), default=0) + 1
    vn = origin.get("country") == "VN"
    cfg = config.section("shipping")
    return {
        "do_number": f"DO-{issued:%Y}-{n:04d}",
        "invoice_number": invoice["invoice_number"],
        "po_number": invoice["po_number"],
        "shipper": invoice["supplier"],
        "consignee": cfg.get("consignee", "Koda Ltd"),
        "origin_country": origin.get("country"),
        "port_en": origin.get("port_en"),
        "port_vi": origin.get("port_vi"),
        "destination_en": cfg.get("destination_en", "Singapore"),
        "destination_vi": cfg.get("destination_vi"),
        "incoterm": origin.get("incoterm"),
        "issue_date": issued.isoformat(),
        "eta": (issued + timedelta(days=origin.get("transit_days", 3))).isoformat(),
        "currency": invoice["currency"],
        "goods_value": goods,
        "lines": [{"sku": l.get("sku"), "description": l.get("description"),
                   "description_vi": l.get("description_vi") or (vietnamese.to_vietnamese(l.get("description") or "") if vn else None),
                   "qty": l["qty"], "unit_price": l["unit_price"]} for l in invoice["lines"]],
        "tax_amount": invoice.get("tax_amount", 0),
        "fees": fees,
        "shipping_total": total,
        "shipping_total_vnd": _to_vnd(total, invoice["currency"]) if vn else None,
        "bilingual": vn,
        "status": "issued",
    }


def render_pdf(do: dict) -> bytes:
    """Bilingual (Vietnamese / English) when shipped from Vietnam, English otherwise."""
    pdf, font, t = unicode_pdf()
    bi = do.get("bilingual")
    labels = config.section("shipping").get("labels", {})

    def lbl(vi: str, en: str) -> str:
        return f"{vi} / {en}" if bi else en

    pdf.set_auto_page_break(True, margin=20)
    pdf.add_page()
    pdf.set_margins(18, 18, 18)
    pdf.set_font(font, "B", 14)
    pdf.cell(0, 8, t(vietnamese.company_vi(do["shipper"]) if bi else do["shipper"]), new_x="LMARGIN", new_y="NEXT")
    if bi:
        pdf.set_font(font, "", 9)
        pdf.cell(0, 5, t(f"({do['shipper']})"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    if bi:
        pdf.set_font(font, "B", 17)
        pdf.cell(0, 9, t(labels.get("title_vi", "PHIẾU GIAO HÀNG")), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(font, "B", 12 if bi else 17)
    pdf.cell(0, 7, t(labels.get("title_en", "DELIVERY ORDER")), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    pdf.set_font(font, "", 10)
    rows = [
        (lbl("Số phiếu", "DO No"), do["do_number"]),
        (lbl("Ngày lập", "Issue date"), do["issue_date"]),
        (lbl("Hóa đơn", "Invoice"), do["invoice_number"]),
        (lbl("Đơn đặt hàng", "PO Ref"), do["po_number"]),
        (lbl("Người nhận", "Consignee"), do["consignee"]),
        (lbl("Cảng xếp hàng", "Port of loading"), f"{do['port_vi']} ({do['port_en']})" if bi and do.get("port_vi") else do["port_en"]),
        (lbl("Cảng dỡ hàng", "Port of discharge"),
         f"{do['destination_vi']} ({do['destination_en']})" if bi and do.get("destination_vi") else do["destination_en"]),
        (lbl("Điều kiện giao hàng", "Incoterm"), do.get("incoterm") or "-"),
        (lbl("Ngày dự kiến đến", "ETA"), do["eta"]),
    ]
    for label, value in rows:
        pdf.cell(0, 6, t(f"{label}: {value}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    widths = [30, 124, 20]
    pdf.set_font(font, "B", 9)
    pdf.set_fill_color(235, 231, 225)
    for w, head, align in zip(widths, [lbl("Mã hàng", "SKU"), lbl("Tên hàng hóa", "Description"), lbl("SL", "Qty")], "LLR"):
        pdf.cell(w, 8, t(head), border="B", align=align, fill=True)
    pdf.ln()
    pdf.set_font(font, "", 9)
    for line in do["lines"]:
        desc = line["description"] or ""
        if bi and line.get("description_vi") and line["description_vi"] != desc:
            desc = f"{line['description_vi']} / {desc}"
        for w, text, align in zip(widths, [line["sku"] or "-", desc, str(line["qty"])], "LLR"):
            pdf.cell(w, 7, t(text), border="B", align=align)
        pdf.ln()
    pdf.ln(6)

    pdf.set_font(font, "B", 10)
    pdf.cell(0, 7, t(lbl("Chi phí vận chuyển", "Shipping fees")), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(font, "", 9)
    cur = do["currency"]
    for fee in do["fees"]:
        name = f"{fee['vi']} / {fee['en']}" if bi and fee.get("vi") else fee["en"]
        pdf.cell(144, 6, t(name))
        pdf.cell(30, 6, f"{cur} {fee['amount']:,.2f}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(font, "B", 10)
    pdf.cell(144, 7, t(lbl("Tổng phí vận chuyển", "Total shipping")), border="T")
    pdf.cell(30, 7, f"{cur} {do['shipping_total']:,.2f}", border="T", align="R", new_x="LMARGIN", new_y="NEXT")
    if do.get("shipping_total_vnd"):
        pdf.set_font(font, "", 9)
        pdf.cell(144, 6, t(lbl("Quy đổi", "Equivalent")))
        pdf.cell(30, 6, f"{vietnamese.format_number(do['shipping_total_vnd'], 0)} VND", align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(10)
    pdf.set_font(font, "", 8)
    pdf.set_text_color(110)
    note = (f"Giá trị hàng hóa / Goods value: {cur} {do['goods_value']:,.2f}. " if bi else f"Goods value: {cur} {do['goods_value']:,.2f}. ") \
        + ("Tài liệu thử nghiệm / Generated test document." if bi else "Generated test document.")
    pdf.multi_cell(0, 4, t(note))
    return bytes(pdf.output())


def build_for_order(order: dict, existing: list[dict], today: date | None = None) -> dict:
    """The delivery order made when a sales order is approved in the Order Queue.

    Same document as for a matched invoice, but the seller ships to the order's customer.
    """
    cfg = config.section("shipping")
    seller = cfg.get("seller", "Spectra Pte Ltd")
    customer = (order.get("counterparty") or "").strip() or "Customer"
    reference = order.get("order_number") or order["id"]
    invoice = {
        "invoice_number": (order.get("invoice") or {}).get("invoice_number") or f"INV-{reference}",
        "po_number": reference,
        "supplier": seller,
        "currency": order.get("currency") or "SGD",
        "lines": [{"sku": l.get("sku"), "description": l.get("description"),
                   "qty": l.get("quantity") or 0, "unit_price": l.get("unit_price") or 0}
                  for l in order.get("lines", [])],
        "tax_amount": 0,
    }
    do = build(invoice, existing, today)
    do.update({
        "consignee": customer,
        "port_en": cfg.get("seller_port_en", f"{seller} warehouse, Singapore"),
        "destination_en": customer,
        "destination_vi": None,
        "incoterm": f"DAP {customer}",
        "order_id": order["id"],
        "source": "order",
    })
    if order.get("delivery_date"):
        do["eta"] = order["delivery_date"]
    return do
