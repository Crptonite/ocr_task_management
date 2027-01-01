"""Tests for Aeric's 6a (Part 1) PO Intake, fuzzy SKU matching, validation & clarification email."""
import base64
import io

import pytest
from fastapi.testclient import TestClient
from fpdf import FPDF

from app import database, store
from app.ai import llm
from app.main import app
from app.services import documents, supabase_store
from aeric import email_inbox, po_parser
from aeric.service import SAMPLES

client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolate_aeric_tests(monkeypatch, tmp_path):
    """Mirror backend/tests/conftest.py so tests inside aeric/ never hit live APIs, DBs, or repo CSVs."""
    monkeypatch.setattr(llm, "api_key", lambda: None)
    monkeypatch.setattr(supabase_store, "enabled", lambda: False)
    monkeypatch.setattr(documents, "CSV_PATH", tmp_path / "documents.csv")
    monkeypatch.setenv("DATABASE_URL", "off")
    monkeypatch.delenv("POWER_AUTOMATE_WEBHOOK_SECRET", raising=False)
    email_inbox.reset_inbox()
    database.close()
    yield
    email_inbox.reset_inbox()
    database.close()


def _make_pdf(text: str) -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for line in text.replace("—", "-").strip().splitlines():
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def test_samples_endpoint_returns_demo_pos():
    store.reset()
    res = client.get("/api/po-intake/samples")
    assert res.status_code == 200
    ids = {s["id"] for s in res.json()}
    assert {"clean", "missing", "typo", "email", "csv"} <= ids


def test_clean_multi_sku_po_and_submit():
    store.reset()
    res = client.post("/api/po-intake", data={"text": SAMPLES["clean"]["text"]})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ready"
    assert body["can_submit"] is True
    assert body["meta"]["ai_used"] is False
    assert body["meta"]["tokens"] == 0
    assert body["summary"]["lines"] == 5
    assert body["summary"]["exact"] == 5
    assert body["po"]["port"] == "Los Angeles, USA"

    sub = client.post("/api/po-intake/submit", json={**body["po"], "created_by": "Aeric", "source": "Pottery Barn"})
    assert sub.status_code == 201
    order = sub.json()["order"]
    assert order["order_number"] == "PB-2026-44718"
    assert len(order["lines"]) == 5
    assert order["status"] == "extracted"
    store.reset()


def test_csv_and_pdf_po_parse_without_ai():
    store.reset()
    csv_bytes = SAMPLES["csv"]["text"].encode("utf-8")
    r_csv = client.post("/api/po-intake", files={"file": ("west_elm.csv", csv_bytes, "text/csv")})
    assert r_csv.status_code == 200
    assert r_csv.json()["status"] == "ready"
    assert r_csv.json()["meta"]["input"] == "csv"
    assert r_csv.json()["meta"]["method"] == "rules"
    assert r_csv.json()["summary"]["lines"] == 4

    pdf_bytes = _make_pdf(SAMPLES["clean"]["text"])
    r_pdf = client.post("/api/po-intake", files={"file": ("pb_po.pdf", pdf_bytes, "application/pdf")})
    assert r_pdf.status_code == 200
    assert r_pdf.json()["status"] == "ready"
    assert r_pdf.json()["meta"]["input"] == "pdf-text"
    assert r_pdf.json()["summary"]["exact"] == 5


def test_missing_port_and_delivery_date_blocks_submit_and_drafts_email():
    store.reset()
    res = client.post("/api/po-intake", data={"text": SAMPLES["missing"]["text"]})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "needs_attention"
    assert body["can_submit"] is False
    assert body["fields"]["port"]["state"] == "missing"
    assert body["fields"]["delivery_date"]["state"] == "missing"

    # Blocking error prevents queuing
    blocked = client.post("/api/po-intake/submit", json=body["po"])
    assert blocked.status_code == 409

    # Clarification email lists exact missing fields
    email_res = client.post("/api/po-intake/email", json=body["po"])
    assert email_res.status_code == 200
    mail = email_res.json()
    assert "Port of destination" in mail["body"]
    assert "Delivery date" in mail["body"]
    assert mail["to"] == "orders@crateandbarrel.example"
    assert mail["mailto"].startswith("mailto:")


def test_one_digit_sku_typo_suggests_fix_and_revalidates():
    store.reset()
    res = client.post("/api/po-intake", data={"text": SAMPLES["typo"]["text"]})
    assert res.status_code == 200
    body = res.json()
    assert body["can_submit"] is False
    assert body["lines"][0]["match"]["status"] == "typo"
    assert body["lines"][0]["match"]["suggested_sku"] == "KD-CH-2047"
    assert body["lines"][2]["match"]["status"] == "typo"
    assert body["lines"][2]["match"]["suggested_sku"] == "KD-SB-4402"

    # Clarification email names both mismatched SKUs and suggestions
    mail = client.post("/api/po-intake/email", json=body["po"]).json()
    assert "KD-CH-2041" in mail["body"] and "KD-CH-2047" in mail["body"]
    assert "KD-SB-4403" in mail["body"] and "KD-SB-4402" in mail["body"]

    # Accept the suggested SKUs and re-validate
    edited = {**body["po"], "lines": list(body["po"]["lines"])}
    edited["lines"][0] = {**edited["lines"][0], "sku": body["lines"][0]["match"]["suggested_sku"]}
    edited["lines"][2] = {**edited["lines"][2], "sku": body["lines"][2]["match"]["suggested_sku"]}
    recheck = client.post("/api/po-intake/validate", json=edited)
    assert recheck.status_code == 200
    assert recheck.json()["status"] == "ready"
    assert recheck.json()["can_submit"] is True


def test_hybrid_ai_fallback_keeps_deterministic_fields(monkeypatch):
    store.reset()
    monkeypatch.setattr(llm, "api_key", lambda: "test-key")
    monkeypatch.setattr(
        po_parser,
        "_ai_read",
        lambda filename, content, text: {
            "tokens": 312,
            "po": {
                "po_number": "AI-OVERRIDE-IGNORE",
                "buyer": "RH",
                "buyer_email": "buyer@rh.example",
                "port": "Oakland, USA",
                "order_date": "2026-11-09",
                "delivery_date": "2027-01-30",
                "currency": "USD",
                "lines": [{"sku": "KD-LC-7105", "description": "Linden lounge chair", "quantity": 10, "unit_price": 540.0, "amount": 5400.0}],
            },
        },
    )
    # Messy text has PO Number & Buyer only (no lines) -> triggers hybrid fallback without overwriting rules
    res = client.post("/api/po-intake", data={"text": "PO Number: RH-9001\nBuyer: RH Home"})
    assert res.status_code == 200
    body = res.json()
    assert body["meta"]["method"] == "hybrid"
    assert body["meta"]["ai_used"] is True
    assert body["meta"]["tokens"] == 312
    assert body["po"]["po_number"] == "RH-9001"
    assert body["po"]["port"] == "Oakland, USA"
    assert body["status"] == "ready"


def test_upload_error_handling():
    assert client.post("/api/po-intake").status_code == 400
    assert client.post("/api/po-intake", files={"file": ("bad.exe", b"mz", "application/octet-stream")}).status_code == 415
    assert client.post("/api/po-intake", files={"file": ("empty.txt", b"", "text/plain")}).status_code == 400
    assert client.post("/api/po-intake", files={"file": ("fake.pdf", b"not-a-pdf", "application/pdf")}).status_code == 415


def test_destination_label_variants_fill_the_port():
    for label in ("Destination", "Final Destination", "Ship to Port", "Destination Port"):
        po, _ = po_parser.parse_po("po.txt", text=f"PO Number: A1\nBuyer: Z\n{label}: Hanoi\n")
        assert po["port"] == "Hanoi", label


def test_incomplete_sku_row_is_preserved_and_exact_sku_is_canonicalized():
    po, _ = po_parser.parse_po("po.txt", text="PO Number: A1\nBuyer: Z\nPort: LA\nOrder Date: 2026-11-10\nDelivery Date: 2027-01-01\nKD-CH-2047 | Chair | 10\n")
    assert len(po["lines"]) == 1
    assert po["lines"][0]["quantity"] == 10
    assert po["lines"][0]["unit_price"] is None

    store.reset()
    res = client.post("/api/po-intake/validate", json={
        "po_number": "A1", "buyer": "Z", "port": "LA",
        "order_date": "2026-11-10", "delivery_date": "2027-01-01",
        "lines": [{"sku": "kd\u2013ch\u20132047", "quantity": 1, "unit_price": 145}],
    })
    assert res.status_code == 200
    assert res.json()["po"]["lines"][0]["sku"] == "KD-CH-2047"
    assert res.json()["status"] == "ready"


def test_camera_scan_image_uses_ocr_or_ai_cleanly(monkeypatch):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (80, 80), "white").save(buf, format="JPEG")
    jpg = buf.getvalue()

    # Path A: local Tesseract OCR extracts a clean PO photo with 0 AI tokens
    store.reset()
    monkeypatch.setattr(po_parser, "_try_ocr_image", lambda _b: SAMPLES["clean"]["text"])
    r_ocr = client.post("/api/po-intake", files={"file": ("scan-note.jpg", jpg, "image/jpeg")})
    assert r_ocr.status_code == 200
    assert r_ocr.json()["meta"]["method"] == "ocr"
    assert r_ocr.json()["meta"]["ai_used"] is False
    assert r_ocr.json()["meta"]["tokens"] == 0
    assert r_ocr.json()["status"] == "ready"

    # Path B: handwritten/unreadable photo falls back to OpenAI Vision when key is set
    monkeypatch.setattr(po_parser, "_try_ocr_image", lambda _b: None)
    monkeypatch.setattr(llm, "api_key", lambda: "test-key")
    monkeypatch.setattr(
        po_parser,
        "_ai_read",
        lambda filename, content, text: {
            "tokens": 240,
            "po": {
                "po_number": "SCAN-101",
                "buyer": "Pottery Barn Inc.",
                "buyer_email": "sourcing@potterybarn.example",
                "port": "Los Angeles, USA",
                "order_date": "2026-11-12",
                "delivery_date": "2027-02-01",
                "currency": "USD",
                "lines": [{"sku": "KD-CH-2047", "description": "Ashby oak dining chair", "quantity": 10, "unit_price": 145.0, "amount": 1450.0}],
            },
        },
    )
    r_ai = client.post("/api/po-intake", files={"file": ("handwritten-note.jpg", jpg, "image/jpeg")})
    assert r_ai.status_code == 200
    assert r_ai.json()["meta"]["method"] == "ai"
    assert r_ai.json()["meta"]["ai_used"] is True
    assert r_ai.json()["status"] == "ready"


def test_confidence_scoring_clean_missing_and_typo_fix():
    store.reset()
    clean = client.post("/api/po-intake", data={"text": SAMPLES["clean"]["text"]}).json()
    assert clean["confidence"]["tier"] == "high"
    assert clean["confidence"]["overall"] >= 0.90
    assert clean["fields"]["po_number"]["confidence"]["score"] >= 0.95
    assert clean["fields"]["port"]["confidence"]["tier"] == "high"
    assert clean["lines"][0]["confidence"]["score"] == 1.0
    assert "5/5 required fields" in clean["confidence"]["breakdown"]

    missing = client.post("/api/po-intake", data={"text": SAMPLES["missing"]["text"]}).json()
    assert missing["fields"]["port"]["confidence"]["score"] == 0.0
    assert missing["fields"]["port"]["confidence"]["tier"] == "low"
    assert missing["confidence"]["overall"] < clean["confidence"]["overall"]

    typo = client.post("/api/po-intake", data={"text": SAMPLES["typo"]["text"]}).json()
    assert typo["lines"][0]["confidence"]["score"] < 1.0
    edited = {**typo["po"], "lines": list(typo["po"]["lines"])}
    edited["lines"][0] = {**edited["lines"][0], "sku": typo["lines"][0]["match"]["suggested_sku"]}
    edited["lines"][2] = {**edited["lines"][2], "sku": typo["lines"][2]["match"]["suggested_sku"]}
    fixed = client.post("/api/po-intake/validate", json=edited).json()
    assert fixed["lines"][0]["confidence"]["score"] == 1.0
    assert fixed["confidence"]["tier"] == "high"
    assert fixed["fields"]["port"]["confidence"]["source"] == "verified"


def test_power_automate_webhook_html_email_and_deduplication():
    store.reset()
    payload = {
        "from": "Pottery Barn Sourcing <sourcing@potterybarn.example>",
        "subject": "PO PB-2026-44718",
        "message_id": "msg-dedup-001",
        "body": (
            "<html><body><style>.x{color:red}</style>"
            "<p>PO Number: PB-2026-44718<br/>Buyer: Pottery Barn Inc.<br/>"
            "Order Date: 2026-11-10<br/>Delivery Date: 2027-01-22<br/>"
            "Port of Destination: Los Angeles, USA<br/>Currency: USD</p>"
            "<table><tr><th>SKU</th><th>Description</th><th>Qty</th><th>Unit Price</th></tr>"
            "<tr><td>KD-CH-2047</td><td>Ashby oak dining chair</td><td>120</td><td>145.00</td></tr>"
            "<tr><td>KD-TB-3110</td><td>Ashby extending dining table</td><td>30</td><td>1280.00</td></tr>"
            "</table></body></html>"
        ),
        "attachments": [],
    }
    first = client.post("/api/po-intake/webhooks/power-automate", json=payload)
    assert first.status_code == 201
    data = first.json()
    assert data["duplicate"] is False
    assert data["auth"] == "demo-open"
    assert data["result"]["meta"]["ai_used"] is False
    assert data["result"]["po"]["buyer_email"] == "sourcing@potterybarn.example"
    assert data["result"]["fields"]["buyer_email"]["confidence"]["source"] == "email_header"
    assert data["result"]["summary"]["exact"] == 2
    assert data["result"]["confidence"]["tier"] == "high"

    # Retry with the same message_id must return 200 duplicate without adding a second row
    dup = client.post("/api/po-intake/webhooks/power-automate", json=payload)
    assert dup.status_code == 200
    assert dup.json()["duplicate"] is True
    assert client.get("/api/po-intake/inbox").json()["counts"]["total"] == 1


def test_power_automate_webhook_base64_csv_and_pdf_attachments():
    store.reset()
    csv_b64 = base64.b64encode(SAMPLES["csv"]["text"].encode("utf-8")).decode("ascii")
    r_csv = client.post(
        "/api/po-intake/webhooks/power-automate",
        json={
            "sender": "vendor-ops@westelm.example",
            "subject": "CSV PO attached",
            "message_id": "msg-csv-001",
            "body": "<p>See attached CSV.</p>",
            "attachments": [{"name": "west_elm.csv", "content_type": "text/csv", "content_bytes": csv_b64}],
        },
    )
    assert r_csv.status_code == 201
    assert r_csv.json()["item"]["attachment_name"] == "west_elm.csv"
    assert r_csv.json()["result"]["summary"]["lines"] == 4
    assert r_csv.json()["result"]["status"] == "ready"

    pdf_b64 = base64.b64encode(_make_pdf(SAMPLES["clean"]["text"])).decode("ascii")
    r_pdf = client.post(
        "/api/po-intake/webhooks/power-automate",
        json={
            "sender": "sourcing@potterybarn.example",
            "subject": "PDF PO attached",
            "message_id": "msg-pdf-001",
            "body": "",
            "attachments": [{"name": "pb_po.pdf", "content_type": "application/pdf", "content_bytes": pdf_b64}],
        },
    )
    assert r_pdf.status_code == 201
    assert r_pdf.json()["item"]["attachment_name"] == "pb_po.pdf"
    assert r_pdf.json()["result"]["summary"]["exact"] == 5


def test_power_automate_webhook_security_and_invalid_attachments(monkeypatch):
    store.reset()
    monkeypatch.setenv("POWER_AUTOMATE_WEBHOOK_SECRET", "top-secret-123")
    base_payload = {
        "sender": "buyer@example.com",
        "subject": "PO Test",
        "body": SAMPLES["clean"]["text"],
        "attachments": [],
    }
    assert client.post("/api/po-intake/webhooks/power-automate", json=base_payload).status_code == 401
    assert client.post(
        "/api/po-intake/webhooks/power-automate",
        json=base_payload,
        headers={"X-Webhook-Secret": "wrong"},
    ).status_code == 401
    ok = client.post(
        "/api/po-intake/webhooks/power-automate",
        json=base_payload,
        headers={"X-Webhook-Secret": "top-secret-123"},
    )
    assert ok.status_code == 201
    assert ok.json()["auth"] == "secret-verified"

    bad_ext = base64.b64encode(b"MZ").decode("ascii")
    assert client.post(
        "/api/po-intake/webhooks/power-automate",
        json={**base_payload, "attachments": [{"name": "virus.exe", "content_bytes": bad_ext}]},
        headers={"X-Webhook-Secret": "top-secret-123"},
    ).status_code == 415

    fake_pdf = base64.b64encode(b"not-a-pdf").decode("ascii")
    assert client.post(
        "/api/po-intake/webhooks/power-automate",
        json={**base_payload, "attachments": [{"name": "fake.pdf", "content_bytes": fake_pdf}]},
        headers={"X-Webhook-Secret": "top-secret-123"},
    ).status_code == 415

    assert client.post(
        "/api/po-intake/webhooks/power-automate",
        json={**base_payload, "attachments": [{"name": "bad.txt", "content_bytes": "!!!not-base64!!!"}]},
        headers={"X-Webhook-Secret": "top-secret-123"},
    ).status_code == 400


def test_email_inbox_simulate_and_lifecycle():
    store.reset()
    for scenario in ("outlook_clean", "outlook_typo", "outlook_attachment"):
        r = client.post("/api/po-intake/inbox/simulate", json={"scenario": scenario})
        assert r.status_code == 201, scenario

    assert client.post("/api/po-intake/inbox/simulate", json={"scenario": "nope"}).status_code == 400

    listing = client.get("/api/po-intake/inbox")
    assert listing.status_code == 200
    body = listing.json()
    assert body["counts"]["total"] == 3
    assert body["counts"]["pending_review"] == 3
    item_id = body["items"][0]["id"]

    detail = client.get(f"/api/po-intake/inbox/{item_id}")
    assert detail.status_code == 200
    assert detail.json()["result"]["confidence"]["overall"] > 0

    queued = client.post(f"/api/po-intake/inbox/{item_id}/mark-queued", json={"order_id": "ord-99"})
    assert queued.status_code == 200
    assert queued.json()["item"]["status"] == "queued"
    assert queued.json()["item"]["linked_order_id"] == "ord-99"
    assert client.get("/api/po-intake/inbox").json()["counts"]["queued"] == 1

    assert client.delete(f"/api/po-intake/inbox/{item_id}").status_code == 200
    assert client.get(f"/api/po-intake/inbox/{item_id}").status_code == 404
    assert client.post("/api/po-intake/inbox/eml-999/mark-queued", json={"order_id": "ord-1"}).status_code == 404
    assert client.delete("/api/po-intake/inbox/eml-999").status_code == 404
