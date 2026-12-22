"""The shipping document pack for a delivery order, downloadable as one ZIP.

Owner: Lucas. Shipping paperwork usually sits in separate silos (carrier, forwarder, supplier,
accounts). This builds all of it from the one matched invoice so it agrees line by line:
delivery order, bill of lading, freight-forwarding instruction, packing list and commercial
invoice, plus a manifest.json. Goods from Vietnam get Vietnamese / English documents.
Names, packing weights and titles come from the `shipping` section of app/ai/prompts.yaml.
"""
import io
import json
import math
import zipfile

from app.ai import config
from app.services import delivery_orders, vietnamese
from app.services.pdf_fonts import unicode_pdf

KINDS = ("bill_of_lading", "forwarding", "packing_list", "commercial_invoice")


def packing(do: dict) -> list[dict]:
    cfg = config.section("shipping").get("packing", {})
    default = cfg.get("default", {"units_per_carton": 50, "kg_per_unit": 1.0})
    tare = cfg.get("carton_tare_kg", 1.5)
    rows = []
    for line in do["lines"]:
        spec = {**default, **cfg.get("skus", {}).get(line.get("sku") or "", {})}
        cartons = math.ceil(line["qty"] / spec["units_per_carton"])
        net = round(line["qty"] * spec["kg_per_unit"], 1)
        rows.append({**line, "cartons": cartons, "net_kg": net, "gross_kg": round(net + cartons * tare, 1)})
    return rows


def _vessel(do: dict) -> str:
    n = int(do["do_number"].rsplit("-", 1)[-1])
    return f"{config.section('shipping').get('vessel_prefix', 'VESSEL')} V.{26000 + n}"


class _Doc:
    """Shared layout: letterhead, bilingual title, label/value rows, a table, notes."""

    def __init__(self, do: dict, kind_vi: str | None, kind_en: str):
        self.do = do
        self.bi = bool(do.get("bilingual"))
        self.pdf, self.font, self.t = unicode_pdf()
        pdf = self.pdf
        pdf.set_auto_page_break(True, margin=20)
        pdf.add_page()
        pdf.set_margins(16, 16, 16)
        pdf.set_font(self.font, "B", 13)
        pdf.cell(0, 7, self.t(vietnamese.company_vi(do["shipper"]) if self.bi else do["shipper"]), new_x="LMARGIN", new_y="NEXT")
        if self.bi:
            pdf.set_font(self.font, "", 9)
            pdf.cell(0, 5, self.t(f"({do['shipper']})"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        if self.bi and kind_vi:
            pdf.set_font(self.font, "B", 16)
            pdf.cell(0, 8, self.t(kind_vi), align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(self.font, "B", 11 if self.bi else 16)
        pdf.cell(0, 7, self.t(kind_en), align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    def lbl(self, vi: str, en: str) -> str:
        return f"{vi} / {en}" if self.bi else en

    def rows(self, rows: list[tuple[str, str]]):
        self.pdf.set_font(self.font, "", 9.5)
        for label, value in rows:
            self.pdf.multi_cell(0, 5.5, self.t(f"{label}: {value}"), new_x="LMARGIN", new_y="NEXT")
        self.pdf.ln(3)

    def table(self, heads: list[str], widths: list[int], body: list[list], aligns: str):
        pdf = self.pdf
        pdf.set_font(self.font, "B", 8.5)
        pdf.set_fill_color(235, 231, 225)
        for w, h, a in zip(widths, heads, aligns):
            pdf.cell(w, 7, self.t(h), border="B", align=a, fill=True)
        pdf.ln()
        pdf.set_font(self.font, "", 8.5)
        for row in body:
            for w, text, a in zip(widths, row, aligns):
                pdf.cell(w, 6.5, self.t(str(text)), border="B", align=a)
            pdf.ln()
        pdf.ln(3)

    def desc(self, line: dict) -> str:
        d = line.get("description") or ""
        if self.bi and line.get("description_vi") and line["description_vi"] != d:
            return f"{line['description_vi']} / {d}"
        return d

    def note(self, text: str):
        self.pdf.ln(4)
        self.pdf.set_font(self.font, "", 8)
        self.pdf.set_text_color(110)
        self.pdf.multi_cell(0, 4, self.t(text))
        self.pdf.set_text_color(0)

    def output(self) -> bytes:
        return bytes(self.pdf.output())


def _title(kind: str) -> tuple[str | None, str]:
    t = config.section("shipping").get("documents", {}).get(kind, {})
    return t.get("vi"), t.get("en", kind.replace("_", " ").upper())


def _ports(d: _Doc) -> list[tuple[str, str]]:
    do = d.do
    pol = f"{do['port_vi']} ({do['port_en']})" if d.bi and do.get("port_vi") else do["port_en"]
    pod = f"{do['destination_vi']} ({do['destination_en']})" if d.bi and do.get("destination_vi") else do["destination_en"]
    return [(d.lbl("Cảng xếp hàng", "Port of loading"), pol), (d.lbl("Cảng dỡ hàng", "Port of discharge"), pod)]


def bill_of_lading(do: dict) -> bytes:
    d = _Doc(do, *_title("bill_of_lading"))
    pack = packing(do)
    cfg = config.section("shipping")
    d.rows([
        (d.lbl("Số vận đơn", "B/L No"), f"BL-{do['do_number'][3:]}"),
        (d.lbl("Người gửi hàng", "Shipper"), do["shipper"]),
        (d.lbl("Người nhận hàng", "Consignee"), do["consignee"]),
        (d.lbl("Bên được thông báo", "Notify party"), "Same as consignee"),
        (d.lbl("Hãng tàu", "Carrier"), cfg.get("carrier", "-")),
        (d.lbl("Tàu / Chuyến", "Vessel / Voyage"), _vessel(do)),
        *_ports(d),
        (d.lbl("Ngày xếp hàng", "Shipped on board"), do["issue_date"]),
        (d.lbl("Cước phí", "Freight"), "Prepaid" if (do.get("incoterm") or "").startswith(("CIF", "DAP")) else "Collect"),
        (d.lbl("Tham chiếu", "References"), f"{do['invoice_number']} / {do['po_number']} / {do['do_number']}"),
    ])
    d.table([d.lbl("Ký mã hiệu", "Marks"), d.lbl("Mô tả hàng hóa", "Description of goods"), d.lbl("Kiện", "Ctns"), d.lbl("KL cả bì", "Gross kg")],
            [34, 98, 20, 26], [[p["sku"] or "-", d.desc(p), p["cartons"], f"{p['gross_kg']:,.1f}"] for p in pack], "LLRR")
    d.rows([(d.lbl("Tổng cộng", "Total"), f"{sum(p['cartons'] for p in pack)} cartons, {sum(p['gross_kg'] for p in pack):,.1f} kg")])
    d.note("Shipped on board in apparent good order and condition. Generated test document - not a negotiable bill of lading.")
    return d.output()


def forwarding_instruction(do: dict) -> bytes:
    d = _Doc(do, *_title("forwarding"))
    pack = packing(do)
    d.rows([
        (d.lbl("Gửi", "To"), config.section("shipping").get("forwarder", "Freight forwarder")),
        (d.lbl("Số tham chiếu", "Our ref"), do["do_number"]),
        (d.lbl("Dịch vụ", "Service"), "Sea freight LCL, port to door" if do.get("origin_country") == "VN" else "Local delivery"),
        (d.lbl("Điều kiện giao hàng", "Incoterm"), do.get("incoterm") or "-"),
        *_ports(d),
        (d.lbl("Ngày dự kiến đến", "Required ETA"), do["eta"]),
        (d.lbl("Hàng hóa", "Cargo"), f"{sum(p['cartons'] for p in pack)} cartons, {sum(p['gross_kg'] for p in pack):,.1f} kg gross"),
    ])
    cur = do["currency"]
    d.table([d.lbl("Hạng mục phí", "Charge"), d.lbl("Số tiền", "Amount")], [140, 38],
            [[f"{f['vi']} / {f['en']}" if d.bi and f.get("vi") else f["en"], f"{cur} {f['amount']:,.2f}"] for f in do["fees"]]
            + [[d.lbl("Tổng", "Total"), f"{cur} {do['shipping_total']:,.2f}"]], "LR")
    d.note("Please book space, arrange export customs clearance and send the draft B/L for approval before sailing. "
           "Attach the packing list and commercial invoice from this pack. Generated test document.")
    return d.output()


def packing_list(do: dict) -> bytes:
    d = _Doc(do, *_title("packing_list"))
    pack = packing(do)
    d.rows([(d.lbl("Số phiếu", "Ref"), do["do_number"]), (d.lbl("Hóa đơn", "Invoice"), do["invoice_number"]),
            (d.lbl("Người nhận", "Consignee"), do["consignee"])])
    body = [[p["sku"] or "-", d.desc(p), p["qty"], p["cartons"], f"{p['net_kg']:,.1f}", f"{p['gross_kg']:,.1f}"] for p in pack]
    body.append(["", d.lbl("Tổng cộng", "Total"), sum(p["qty"] for p in pack), sum(p["cartons"] for p in pack),
                 f"{sum(p['net_kg'] for p in pack):,.1f}", f"{sum(p['gross_kg'] for p in pack):,.1f}"])
    d.table([d.lbl("Mã", "SKU"), d.lbl("Hàng hóa", "Goods"), d.lbl("SL", "Qty"), d.lbl("Kiện", "Ctns"), "Net kg", "Gross kg"],
            [26, 84, 16, 16, 18, 18], body, "LLRRRR")
    d.note("Weights are estimates from the packing table in prompts.yaml. Generated test document.")
    return d.output()


def commercial_invoice(do: dict) -> bytes:
    d = _Doc(do, *_title("commercial_invoice"))
    cur = do["currency"]
    d.rows([
        (d.lbl("Số", "No"), f"CI-{do['invoice_number']}"),
        (d.lbl("Ngày", "Date"), do["issue_date"]),
        (d.lbl("Người bán", "Seller"), do["shipper"]),
        (d.lbl("Người mua", "Buyer"), do["consignee"]),
        (d.lbl("Đơn đặt hàng", "PO Ref"), do["po_number"]),
        (d.lbl("Điều kiện giao hàng", "Incoterm"), do.get("incoterm") or "-"),
        (d.lbl("Xuất xứ", "Country of origin"), {"VN": "Vietnam", "SG": "Singapore"}.get(do.get("origin_country"), "-")),
    ])
    body = [[l["sku"] or "-", d.desc(l), l["qty"], f"{l.get('unit_price', 0):,.2f}", f"{l['qty'] * l.get('unit_price', 0):,.2f}"]
            for l in do["lines"]]
    d.table([d.lbl("Mã", "SKU"), d.lbl("Hàng hóa", "Goods"), d.lbl("SL", "Qty"), d.lbl("Đơn giá", "Unit"), d.lbl("Thành tiền", "Amount")],
            [26, 90, 16, 22, 24], body, "LLRRR")
    d.rows([(d.lbl("Tổng giá trị hàng", "Total goods value"), f"{cur} {do['goods_value']:,.2f}")])
    d.note("For customs purposes. Values agree with the matched supplier invoice. Generated test document.")
    return d.output()


RENDER = {"bill_of_lading": bill_of_lading, "forwarding": forwarding_instruction,
          "packing_list": packing_list, "commercial_invoice": commercial_invoice}


def zip_pack(do: dict) -> bytes:
    n = do["do_number"]
    files = {f"{n}-delivery-order.pdf": delivery_orders.render_pdf(do)}
    files |= {f"{n}-{kind.replace('_', '-')}.pdf": RENDER[kind](do) for kind in KINDS}
    pack = packing(do)
    manifest = {
        "delivery_order": n, "invoice": do["invoice_number"], "po": do["po_number"], "shipper": do["shipper"],
        "bilingual": do.get("bilingual", False), "cartons": sum(p["cartons"] for p in pack),
        "gross_kg": round(sum(p["gross_kg"] for p in pack), 1), "shipping_total": do["shipping_total"],
        "currency": do["currency"], "files": list(files),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return buf.getvalue()


def unzip_documents(content: bytes) -> list[tuple[str, bytes | None]]:
    """(name, bytes) for each PDF / image in an uploaded ZIP; bytes is None for skipped entries."""
    cfg = config.section("shipping").get("zip", {})
    max_files, max_bytes = cfg.get("max_files", 25), cfg.get("max_unzipped_mb", 60) * 1024 * 1024
    out, total = [], 0
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        for info in z.infolist():
            name = info.filename
            if info.is_dir() or name.startswith("__MACOSX/") or name.rsplit("/", 1)[-1].startswith("."):
                continue
            if not name.lower().endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
                out.append((name, None))
                continue
            if len([o for o in out if o[1] is not None]) >= max_files:
                raise ValueError(f"ZIP holds more than {max_files} documents")
            total += info.file_size
            if total > max_bytes:  # sizes come from the archive; checked again on read
                raise ValueError("ZIP is too large once unpacked")
            data = z.read(info)
            if len(data) > info.file_size:
                raise ValueError("ZIP entry larger than declared")
            out.append((name, data))
    return out
