import csv

import pytest
from fastapi.testclient import TestClient

from app import store
from app.ai.extractor import pdf_text
from app.main import app
from app.services import documents

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean():
    store.reset()


def test_matched_invoice_gets_bilingual_delivery_order_with_fees():
    res = client.post("/api/invoices/HHE-30551/delivery-order")
    assert res.status_code == 201
    do = res.json()
    assert do["invoice_number"] == "HHE-30551" and do["shipper"] == "Hanoi Hardwood Exports"
    assert do["bilingual"] and do["port_en"] == "Hai Phong Port"
    assert do["goods_value"] == 6228.0
    fees = {f["en"]: f["amount"] for f in do["fees"]}
    assert fees["Ocean freight"] == round(6228 * 0.03, 2)
    assert fees["Terminal handling charge"] == 45
    assert do["shipping_total"] == round(sum(fees.values()), 2)
    assert do["shipping_total_vnd"] > 0

    text = pdf_text(client.get(f"/api/delivery-orders/{do['do_number']}/pdf").content)
    assert "DELIVERY ORDER" in text and "Ocean freight" in text
    assert "Hai Phong" in text and "Birch plywood panel 18mm" in text
    assert "GIAO" in text.upper()  # Vietnamese title, with or without accents


def test_creating_twice_returns_the_same_document():
    first = client.post("/api/invoices/HHE-30551/delivery-order").json()
    again = client.post("/api/invoices/HHE-30551/delivery-order").json()
    assert first["do_number"] == again["do_number"]
    assert len(client.get("/api/delivery-orders").json()) == 1


def test_only_matched_invoices_ship():
    res = client.post("/api/invoices/DTW-7742/delivery-order")  # a mismatch in the seed data
    assert res.status_code == 409 and "only matched" in res.json()["detail"]
    assert client.post("/api/invoices/NOPE/delivery-order").status_code == 404


def test_delivery_order_shows_in_documents_and_csv(monkeypatch):
    do = client.post("/api/invoices/HHE-30551/delivery-order").json()
    docs = client.get("/api/documents").json()
    inv_row = next(d for d in docs if d["Document"] == "HHE-30551")
    assert inv_row["DeliveryOrder"] == do["do_number"]
    do_row = next(d for d in docs if d["Document"] == do["do_number"])
    assert do_row["Type"] == "Delivery order" and do_row["Status"] == "issued"

    with open(documents.CSV_PATH, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == documents.COLUMNS + ["Currency"]  # API-only keys stay out of the CSV
    assert any(r["Document"] == do["do_number"] for r in rows)

    assert client.delete(f"/api/delivery-orders/{do['do_number']}").status_code == 204
    assert not any(d["Type"] == "Delivery order" for d in client.get("/api/documents").json())


def test_singapore_supplier_gets_english_document():
    pdf = client.get("/api/purchase-orders/PO-2026-0421/invoice.pdf").content
    inv = client.post("/api/invoices/upload", files={"file": ("t.pdf", pdf, "application/pdf")}).json()["invoice"]
    assert inv["match"]["status"] == "matched"
    do = client.post(f"/api/invoices/{inv['invoice_number']}/delivery-order").json()
    assert not do["bilingual"] and do["shipping_total_vnd"] is None
    assert [f["en"] for f in do["fees"]] == ["Local delivery", "Handling"]


def test_shipping_pack_zip_has_every_document():
    import io, json, zipfile
    do = client.post("/api/invoices/HHE-30551/delivery-order").json()
    res = client.get(f"/api/delivery-orders/{do['do_number']}/pack.zip")
    assert res.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(res.content))
    names = z.namelist()
    for part in ("delivery-order", "bill-of-lading", "forwarding", "packing-list", "commercial-invoice"):
        assert any(part in n for n in names), part
    manifest = json.loads(z.read("manifest.json"))
    # BIR-PNL-18: 220 / 20 per carton = 11; DRW-SL-45: 600 / 100 = 6
    assert manifest["cartons"] == 17 and manifest["invoice"] == "HHE-30551"

    bol = pdf_text(z.read(next(n for n in names if "bill-of-lading" in n)))
    assert "BILL OF LADING" in bol and "Hai Phong" in bol and "Collect" in bol
    ci = pdf_text(z.read(next(n for n in names if "commercial-invoice" in n)))
    assert "6,228.00" in ci and "Vietnam" in ci
    pl = pdf_text(z.read(next(n for n in names if "packing-list" in n)))
    assert "PACKING LIST" in pl and "17" in pl


def test_single_pack_document_and_bad_kind():
    do = client.post("/api/invoices/HHE-30551/delivery-order").json()
    assert client.get(f"/api/delivery-orders/{do['do_number']}/documents/forwarding.pdf").content.startswith(b"%PDF")
    assert client.get(f"/api/delivery-orders/{do['do_number']}/documents/bogus.pdf").status_code == 404


def test_batch_upload_opens_a_zip_of_mixed_documents():
    import io, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("en/inv.pdf", client.get("/api/purchase-orders/PO-2026-0412/invoice.pdf").content)
        z.writestr("vi/hoa-don.pdf", client.get("/api/purchase-orders/PO-2026-0418/invoice.pdf", params={"language": "vi"}).content)
        z.writestr("notes.txt", "internal memo")
        z.writestr("__MACOSX/._inv.pdf", "junk")
    body = client.post("/api/invoices/upload-batch", files=[("files", ("docs.zip", buf.getvalue(), "application/zip"))]).json()
    by_file = {r["file"]: r for r in body["results"]}
    assert by_file["docs.zip/en/inv.pdf"]["match"] == "matched"
    assert by_file["docs.zip/vi/hoa-don.pdf"]["language"] == "vi"
    assert by_file["docs.zip/notes.txt"]["status"] == "skipped"
    assert body["summary"] == {"files": 3, "matched": 2, "skipped": 1}
    bad = client.post("/api/invoices/upload-batch", files=[("files", ("x.zip", b"PK\x03\x04broken", "application/zip"))]).json()
    assert bad["results"][0]["status"] == "error"


# ---- created automatically when the Order Queue approves a sales order ----

def _ready(kind: str) -> dict:
    """A new order that passes validation (none of the seeded sales orders do)."""
    res = client.post("/api/orders", json={
        "order_number": f"{'SO' if kind == 'sales' else 'PO'}-AUTO-1", "type": kind,
        "counterparty": "Tampines Polyclinic IT", "order_date": "2026-12-20", "delivery_date": "2027-01-05",
        "currency": "SGD",
        "lines": [{"sku": "LAP-TP-X1", "description": "ThinkPad X1 Carbon Gen 12", "quantity": 2, "unit_price": 2150}],
    })
    assert res.status_code == 201 and res.json()["validation"]["status"] == "ready", res.text
    return res.json()


def test_approving_a_sales_order_creates_its_delivery_order():
    order = _ready("sales")
    approved = client.post(f"/api/orders/{order['id']}/approve", json={"approved_by": "Tester"}).json()
    number = approved["delivery_order"]["do_number"]
    do = client.get(f"/api/delivery-orders/{number}").json()
    assert do["order_id"] == order["id"] and do["source"] == "order"
    assert do["consignee"] == order["counterparty"] and do["po_number"] == order["order_number"]
    assert do["invoice_number"] == approved["invoice"]["invoice_number"]
    assert [l["qty"] for l in do["lines"]] == [l["quantity"] for l in order["lines"]]
    if order.get("delivery_date"):
        assert do["eta"] == order["delivery_date"]
    assert "DELIVERY ORDER" in pdf_text(client.get(f"/api/delivery-orders/{number}/pdf").content)
    rows = {r["Document"]: r for r in client.get("/api/documents").json()}
    assert rows[number]["Type"] == "Delivery order"


def test_approving_a_purchase_order_creates_no_delivery_order():
    order = next(o for o in client.get("/api/orders").json() if o["type"] == "purchase")
    assert order["validation"]["status"] == "ready"
    assert client.post(f"/api/orders/{order['id']}/approve").json()["delivery_order"] is None
    assert client.get("/api/delivery-orders").json() == []


def test_reopening_or_deleting_the_order_withdraws_its_delivery_order():
    order = _ready("sales")
    client.post(f"/api/orders/{order['id']}/approve")
    reopened = client.patch(f"/api/orders/{order['id']}", json={"status": "extracted", "updated_by": "Tester"})
    assert reopened.status_code == 200 and reopened.json()["delivery_order"] is None
    assert client.get("/api/delivery-orders").json() == []

    client.post(f"/api/orders/{order['id']}/approve")
    assert len(client.get("/api/delivery-orders").json()) == 1
    assert client.delete(f"/api/orders/{order['id']}").status_code in (200, 204)
    assert client.get("/api/delivery-orders").json() == []


# ---- created automatically when an invoice matches its purchase order ----

def test_uploading_an_invoice_that_matches_its_po_creates_its_delivery_order():
    pdf = client.get("/api/purchase-orders/PO-2026-0421/invoice.pdf").content
    body = client.post("/api/invoices/upload", files={"file": ("t.pdf", pdf, "application/pdf")}).json()
    inv = body["invoice"]
    assert inv["match"]["status"] == "matched" and body["delivery_order"]
    do = client.get(f"/api/delivery-orders/{body['delivery_order']}").json()
    assert do["invoice_number"] == inv["invoice_number"] and do["po_number"] == "PO-2026-0421"
    assert do["source"] == "invoice"

    assert client.delete(f"/api/invoices/{inv['invoice_number']}").status_code == 204
    assert client.get(f"/api/delivery-orders/{body['delivery_order']}").status_code == 404


def test_sync_ships_only_matched_invoices_and_keeps_order_delivery_orders():
    from app.routers.invoices import sync_delivery_orders
    order = _ready("sales")
    client.post(f"/api/orders/{order['id']}/approve")
    created = sync_delivery_orders()
    dos = client.get("/api/delivery-orders").json()
    by_invoice = {d["invoice_number"]: d for d in dos if d.get("source") == "invoice"}
    assert set(by_invoice) == {"HHE-30551"} and created == [by_invoice["HHE-30551"]["do_number"]]
    assert any(d.get("order_id") == order["id"] for d in dos)
    assert sync_delivery_orders() == []  # nothing new the second time
