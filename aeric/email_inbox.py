"""Power Automate Auto Email Grabbing inbox & payload processor (6a Part 1).

Owner: Aeric. Self-contained store for PO emails pushed by Microsoft Power Automate
(Outlook / Gmail trigger -> HTTP POST). Keeps backend/app/models.py untouched.
"""
import base64
import binascii
from pathlib import Path
import time
import uuid

from app.services.invoice_queue import now_iso
from aeric import po_parser
from aeric.service import SAMPLES, validate_po

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_BODY_CHARS = 100_000
ALLOWED_EXTS = {".pdf", ".csv", ".txt", ".png", ".jpg", ".jpeg", ".webp"}


class InboxError(Exception):
    """Structured HTTP-friendly error raised during email webhook ingestion."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


INBOX: list[dict] = []
_seq = 0


def reset_inbox() -> None:
    global _seq
    INBOX.clear()
    _seq = 0


def _next_id() -> str:
    global _seq
    _seq += 1
    return f"eml-{_seq}"


def summarize(item: dict) -> dict:
    res = item["result"]
    po = res.get("po") or {}
    meta = res.get("meta") or {}
    return {
        "id": item["id"],
        "message_id": item.get("message_id"),
        "sender": item.get("sender"),
        "subject": item.get("subject"),
        "received_at": item.get("received_at"),
        "received_source": item.get("received_source"),
        "attachment_name": item.get("attachment_name"),
        "attachment_count": item.get("attachment_count", 0),
        "status": item["status"],
        "linked_order_id": item.get("linked_order_id"),
        "po_number": po.get("po_number"),
        "buyer": po.get("buyer"),
        "po_status": res.get("status"),
        "can_submit": res.get("can_submit", False),
        "confidence": res.get("confidence"),
        "summary": res.get("summary"),
        "preview": item.get("preview"),
        "parser_method": meta.get("method"),
        "ai_used": meta.get("ai_used", False),
    }


def list_inbox() -> list[dict]:
    return [summarize(item) for item in INBOX]


def get_inbox_item(item_id: str) -> dict | None:
    return next((item for item in INBOX if item["id"] == item_id), None)


def mark_inbox_queued(item_id: str, order_id: str) -> dict | None:
    item = get_inbox_item(item_id)
    if not item:
        return None
    item["status"] = "queued"
    item["linked_order_id"] = order_id
    return item


def delete_inbox_item(item_id: str) -> bool:
    for idx, item in enumerate(INBOX):
        if item["id"] == item_id:
            INBOX.pop(idx)
            return True
    return False


def _decode_attachment(att: dict) -> tuple[str, bytes]:
    raw_name = (att.get("name") or "").strip()
    if not raw_name:
        raise InboxError(400, "Attachment is missing a filename.")
    name = Path(raw_name).name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise InboxError(415, f"{ext or 'This attachment type'} is not supported. Use PDF, CSV, TXT, PNG, JPG or WEBP.")
    encoded = (att.get("content_bytes") or "").strip()
    if not encoded:
        raise InboxError(400, f"Attachment {name} has no content.")
    try:
        content = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InboxError(400, f"Attachment {name} contains invalid base64 data.") from exc
    if not content:
        raise InboxError(400, f"Attachment {name} is empty.")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise InboxError(413, f"Attachment {name} is larger than 10 MB.")
    if ext == ".pdf" and not content.startswith(b"%PDF"):
        raise InboxError(415, f"Attachment {name} is not a valid PDF.")
    return name, content


def _merge_po(primary: dict, primary_meta: dict, fallback: dict, fallback_meta: dict) -> tuple[dict, dict]:
    merged = {**primary}
    fc = dict(primary_meta.get("field_confidence") or {})
    fb_fc = fallback_meta.get("field_confidence") or {}
    for key in po_parser.ALL_HEADER_FIELDS:
        if not merged.get(key) and fallback.get(key):
            merged[key] = fallback[key]
            if key in fb_fc:
                fc[key] = fb_fc[key]
    if not merged.get("lines") and fallback.get("lines"):
        merged["lines"] = fallback["lines"]
    meta = {**primary_meta, "field_confidence": fc}
    if not primary.get("lines") and fallback.get("lines"):
        meta["input"] = fallback_meta.get("input", meta.get("input"))
    return merged, meta


def process_power_automate_email(
    payload: dict,
    catalog: list[dict],
    existing_orders: list[dict],
    *,
    received_source: str = "power_automate",
) -> tuple[dict, bool]:
    """Ingest a Power Automate email JSON payload. Returns (inbox_item, is_duplicate)."""
    started = time.perf_counter()
    sender = (payload.get("sender") or payload.get("from") or "").strip() or "unknown sender"
    subject = (payload.get("subject") or "").strip()
    body = payload.get("body") or ""
    received_at = (payload.get("received_at") or "").strip() or now_iso()
    message_id = (payload.get("message_id") or "").strip() or None
    attachments = payload.get("attachments") or []

    if len(body) > MAX_BODY_CHARS:
        raise InboxError(413, "Email body is too long (100,000 characters max).")
    if not (body.strip() or subject or attachments):
        raise InboxError(400, "Email has neither body content nor attachments.")

    if message_id:
        existing = next((i for i in INBOX if i.get("message_id") == message_id), None)
        if existing is not None:
            return existing, True

    decoded: list[tuple[str, bytes]] = [_decode_attachment(att) for att in attachments]

    po, meta = None, None
    source_label = f"email: {subject[:48] or sender}"
    used_attachment_name = decoded[0][0] if decoded else None

    for att_name, att_bytes in decoded:
        cand_po, cand_meta = po_parser.parse_po(att_name, content=att_bytes)
        if po is None:
            po, meta = cand_po, cand_meta
            used_attachment_name = att_name
            source_label = f"email attachment: {att_name}"
        if cand_po.get("lines"):
            po, meta = cand_po, cand_meta
            used_attachment_name = att_name
            source_label = f"email attachment: {att_name}"
            break

    clean_body = po_parser.strip_html(body)
    if po is None or not po.get("lines"):
        combined = "\n".join(p for p in (subject, clean_body) if p.strip())
        if combined.strip():
            body_po, body_meta = po_parser.parse_po(f"email: {subject[:40] or sender}", text=combined)
            if po is None:
                po, meta = body_po, body_meta
            else:
                po, meta = _merge_po(po, meta, body_po, body_meta)

    if po is None or meta is None:
        po = po_parser.empty_po()
        meta = {
            "method": "rules",
            "input": "text",
            "ai_used": False,
            "tokens": 0,
            "note": None,
            "field_confidence": {k: po_parser.make_field_confidence("missing") for k in po_parser.ALL_HEADER_FIELDS},
        }

    # Auto-fill buyer_email from the email sender header if the PO body omitted it.
    if not po.get("buyer_email"):
        match = po_parser.EMAIL.search(sender)
        if match:
            po["buyer_email"] = match.group(0)
            fc = dict(meta.get("field_confidence") or {})
            fc["buyer_email"] = po_parser.make_field_confidence("email_header")
            meta["field_confidence"] = fc

    result = validate_po(
        po,
        catalog,
        existing_orders,
        field_confidence=meta.get("field_confidence"),
        method=meta.get("method", "rules"),
    )
    meta.update(
        source=source_label,
        received_source=received_source,
        elapsed_ms=round((time.perf_counter() - started) * 1000, 1),
    )
    result["meta"] = meta

    preview = " ".join(clean_body.split())[:160] or (f"Attachment: {used_attachment_name}" if used_attachment_name else subject)
    item = {
        "id": _next_id(),
        "message_id": message_id,
        "sender": sender,
        "subject": subject or "(No subject)",
        "received_at": received_at,
        "received_source": received_source,
        "attachment_name": used_attachment_name,
        "attachment_count": len(decoded),
        "status": "pending_review",
        "linked_order_id": None,
        "preview": preview,
        "result": result,
    }
    INBOX.insert(0, item)
    return item, False


# ---------- Simulated Power Automate payloads for reliable Week 13 demos ----------

SIMULATED_EMAILS = {
    "outlook_clean": {
        "label": "Outlook HTML PO (Pottery Barn)",
        "hint": "Rich HTML table email with all required fields and 5 exact SKUs.",
        "payload": {
            "sender": "Pottery Barn Sourcing <sourcing@potterybarn.example>",
            "subject": "Purchase Order PB-2026-44718 — Q1 Dining Replenishment",
            "body": (
                "<html><body>"
                "<p>Hi Koda Order Desk,</p>"
                "<p>Please process the purchase order below for our January shipment:</p>"
                "<p><strong>PO Number:</strong> PB-2026-44718<br/>"
                "<strong>Buyer:</strong> Pottery Barn Inc.<br/>"
                "<strong>Order Date:</strong> 2026-11-10<br/>"
                "<strong>Delivery Date:</strong> 2027-01-22<br/>"
                "<strong>Port of Destination:</strong> Los Angeles, USA<br/>"
                "<strong>Currency:</strong> USD</p>"
                "<table>"
                "<tr><th>SKU</th><th>Description</th><th>Qty</th><th>Unit Price</th></tr>"
                "<tr><td>KD-CH-2047</td><td>Ashby oak dining chair</td><td>120</td><td>145.00</td></tr>"
                "<tr><td>KD-TB-3110</td><td>Ashby extending dining table</td><td>30</td><td>1280.00</td></tr>"
                "<tr><td>KD-BN-1520</td><td>Ashby oak bench 1.5m</td><td>30</td><td>420.00</td></tr>"
                "<tr><td>KD-SB-4402</td><td>Harlow teak sideboard</td><td>18</td><td>960.00</td></tr>"
                "<tr><td>KD-ST-6031</td><td>Linden bar stool</td><td>64</td><td>118.00</td></tr>"
                "</table>"
                "<p>Best regards,<br/>Pottery Barn Sourcing Team</p>"
                "</body></html>"
            ),
            "attachments": [],
        },
    },
    "outlook_typo": {
        "label": "Outlook SKU Typo & TBC Port (Costco)",
        "hint": "Contains 1-digit SKU typo (KD-CH-2041) and missing port to demo low confidence & 1-click fix.",
        "payload": {
            "sender": "Costco Furniture Buying <furniture.buying@costco.example>",
            "subject": "Urgent PO CW-2026-0924 (Port TBC)",
            "body": (
                "Hi Koda team,\n\n"
                "PO Number: CW-2026-0924\n"
                "Buyer: Costco Wholesale\n"
                "Order Date: 2026-11-14\n"
                "Delivery Date: 2027-02-20\n"
                "Port of Destination: TBC\n"
                "Currency: USD\n\n"
                "SKU | Description | Qty | Unit Price\n"
                "KD-CH-2041 | Ashby oak dining chair | 200 | 145.00\n"
                "KD-TB-3110 | Ashby extending dining table | 50 | 1280.00\n"
            ),
            "attachments": [],
        },
    },
    "outlook_attachment": {
        "label": "Outlook + CSV Attachment (West Elm)",
        "hint": "Power Automate payload carrying a base64-encoded buyer portal CSV.",
        "payload": {
            "sender": "West Elm Vendor Ops <vendor-ops@westelm.example>",
            "subject": "PO WE-55021 CSV Export Attached",
            "body": "<p>Hi team, please find our latest PO CSV attached for booking.</p>",
            "attachments": [
                {
                    "name": "west_elm_po_we55021.csv",
                    "content_type": "text/csv",
                    "content_bytes": base64.b64encode(SAMPLES["csv"]["text"].encode("utf-8")).decode("ascii"),
                }
            ],
        },
    },
}


def build_simulated_payload(scenario: str) -> dict:
    spec = SIMULATED_EMAILS[scenario]
    base = spec["payload"]
    return {
        **base,
        "message_id": f"sim-{scenario}-{uuid.uuid4().hex[:8]}",
        "received_at": now_iso(),
        "attachments": [dict(a) for a in base.get("attachments", [])],
    }
