import pytest
from fastapi.testclient import TestClient

from app import store
from app.ai import config, extractor, llm
from app.main import app
from app.services import pdf_fonts, vietnamese

client = TestClient(app)
PO = "PO-2026-0412"  # Hanoi Hardwood Exports, USD


@pytest.fixture(autouse=True)
def clean():
    store.reset()


def upload(pdf: bytes, name="vi.pdf"):
    return client.post("/api/invoices/upload", files={"file": (name, pdf, "application/pdf")}).json()


@pytest.mark.parametrize("font", ["unicode", "ascii"])
def test_vietnamese_invoice_is_read_and_translated(monkeypatch, font):
    if font == "ascii":  # deployment without a Vietnamese font prints "Hoa don"; it must still read
        monkeypatch.setattr(pdf_fonts, "find_font", lambda: None)
    pdf = client.get(f"/api/purchase-orders/{PO}/invoice.pdf", params={"language": "vi"}).content
    text = extractor.pdf_text(pdf)
    assert "GTGT" in text and "Birch" not in text  # the document itself is Vietnamese

    draft = extractor.extract_invoice("vi.pdf", pdf)
    assert draft["language"] == "vi" and draft["confidence"] == 1.0
    assert draft["supplier"] == "Hanoi Hardwood Exports"
    assert draft["lines"][0]["description"] == "Birch plywood panel 18mm"
    assert draft["lines"][0]["description_vi"].startswith("T")
    assert (draft["lines"][0]["qty"], draft["lines"][0]["unit_price"]) == (220, 21.9)
    assert draft["seller_tax_code"] == "0101234567"
    assert "translated to English" in draft["note"]


def test_vietnamese_upload_matches_and_tax_error_is_caught():
    body = upload(client.get(f"/api/purchase-orders/{PO}/invoice.pdf", params={"language": "vi"}).content)
    assert body["invoice"]["match"]["status"] == "matched"
    assert body["invoice"]["language"] == "vi"

    bad = upload(client.get(f"/api/purchase-orders/{PO}/invoice.pdf", params={"language": "vi", "variant": "tax"}).content)
    assert bad["invoice"]["match"]["status"] == "mismatch"
    assert any("Tax should be" in f["message"] for f in bad["invoice"]["match"]["flags"])


def test_vietnam_specific_validation():
    assert vietnamese.check({"tax_rate": 0.10, "seller_tax_code": "0101234567"}) == []
    assert vietnamese.check({"tax_rate": 0.10, "seller_tax_code": "0101234567-001"}) == []
    problems = vietnamese.check({"tax_rate": 0.09, "seller_tax_code": "12345"})
    assert any("not a Vietnamese VAT rate" in p for p in problems)
    assert any("not 10 or 13 digits" in p for p in problems)
    assert vietnamese.check({"tax_rate": 0})[0].startswith("No seller tax code")


def test_number_and_date_formats():
    assert vietnamese.parse_number("6.228,00") == 6228.0
    assert vietnamese.parse_number("1.000") == 1000
    assert vietnamese.format_number(6228) == "6.228,00"
    assert vietnamese.strip_accents("Số hóa đơn Đà Nẵng") == "So hoa don Da Nang"


def test_word_fallback_translation():
    english, ok = vietnamese.translate("Thùng vải xanh")
    assert ok and "carton" in english and "fabric" in english
    assert vietnamese.translate("Plain English") == ("Plain English", False)


def test_language_is_validated():
    assert client.get(f"/api/purchase-orders/{PO}/invoice.pdf", params={"language": "fr"}).status_code == 422
    assert "vi" in client.get("/api/invoice-languages").json()


def test_prompts_come_from_yaml(monkeypatch, tmp_path):
    custom = tmp_path / "prompts.yaml"
    custom.write_text(config.DEFAULT_FILE.read_text(encoding="utf-8").replace(
        "You extract data from Vietnamese VAT invoices", "CUSTOM VI PROMPT"), encoding="utf-8")
    monkeypatch.setenv("PROMPTS_FILE", str(custom))
    seen = {}

    def fake_read(prompt, schema, filename, content):
        seen["prompt"] = prompt
        raise RuntimeError("stop")

    monkeypatch.setattr(llm, "read_document", fake_read)
    with pytest.raises(RuntimeError):
        llm.read_invoice("x.pdf", b"", vietnamese=True)
    assert seen["prompt"].startswith("CUSTOM VI PROMPT")
    assert config.prompt("invoice").startswith("You extract data from supplier invoices")


def test_batch_upload_processes_every_file():
    files = [
        ("files", ("a.pdf", client.get(f"/api/purchase-orders/{PO}/invoice.pdf").content, "application/pdf")),
        ("files", ("b.pdf", client.get(f"/api/purchase-orders/{PO}/invoice.pdf", params={"language": "vi"}).content, "application/pdf")),
        ("files", ("c.pdf", client.get("/api/purchase-orders/PO-2026-0421/invoice.pdf", params={"variant": "qty"}).content, "application/pdf")),
        ("files", ("scan.png", b"\x89PNG....", "image/png")),
    ]
    before = len(client.get("/api/invoices").json())
    body = client.post("/api/invoices/upload-batch", files=files).json()
    assert [r["status"] for r in body["results"]] == ["added", "added", "added", "draft"]
    assert body["results"][1]["language"] == "vi"
    assert body["summary"] == {"files": 4, "matched": 2, "mismatch": 1, "draft": 1}
    assert len(client.get("/api/invoices").json()) == before + 3
