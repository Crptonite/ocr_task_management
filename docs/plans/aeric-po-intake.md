# AI Coding Plan: Aeric — Module 6a (Part 1) Customer PO Intake & Validation

**Owner:** Aeric (Team Lead, 6a Part 1 — PO Intake, Fuzzy SKU Matching & Order Queue Gatekeeper)  
**Module:** Problem Statement 6a (AI Purchase Order Assistant)

---

## 1. Problem & Business Context
From `docs/meetings/2026-11-05-koda-client-briefing.md`:
- B2B furniture buyers (Pottery Barn, Crate & Barrel, Costco, RH) send Purchase Orders (POs) via PDFs, portal CSVs, free-text emails, or photographed paper notes.
- Orders routinely contain 20–30 SKUs; staff spend hours spotting 1-character SKU typos (`KD-CH-2041` vs `KD-CH-2047`), chasing missing destination ports (`TBC`) or delivery dates, and drafting buyer clarification emails before Vietnam factory scheduling.

## 2. Solution Architecture (`aeric/` Vertical Slice)
- `aeric/po_parser.py` — Hybrid rules-first PO parser: CSV / text-layer PDF / regex table & email extraction (`0 AI tokens`) + optional Tesseract OCR for scans + OpenAI Vision/Structured Outputs fallback only when needed (`ai_used` and `tokens` telemetry returned).
- `aeric/service.py` — Deterministic fuzzy SKU matcher (Levenshtein + `SequenceMatcher` scoring: `exact`, `typo`, `near`, `unknown`), field/line validation (`validate_po`), buyer clarification email generator (`clarification_email`), and 5 demo POs (`clean`, `missing`, `typo`, `email`, `csv`).
- `aeric/router.py` — FastAPI `/api/po-intake` endpoints (`/`, `/validate`, `/email`, `/submit`, `/samples`) with 10 MB upload cap, `%PDF` magic-byte validation, Pydantic bounds, and `409` blocking guard when errors remain.
- `aeric/po_intake.js` — Intake & Validation Studio UI (`#ord-intake`): drag/drop file upload, camera scanner integration (`window.Scanner`), sample chips, inline header/SKU editing, 1-click `Accept SKU`, Buyer Clarification Email modal (`mailto:` + Copy), and Order Queue handoff (`#orders/queue`).
- `aeric/test_po_intake.py` — Pytest suite covering clean POs, CSV/PDF rules, camera scan OCR/AI fallback, missing port/date blocking (`409`), 1-digit SKU typo acceptance, hybrid AI fallback, and invalid upload rejections (`400`/`415`).

---

## 3. Phase 2 Plan — Week 13 Enhancements

> Committed to Git on branch `aeric` **before** the Phase 2 implementation code (IT2134 Rubric D2).

### 3.1 Power Automate Auto Email Grabbing
- **Flow:** Outlook / Gmail (*When a new email arrives (V3)*) → HTTP POST JSON + optional base64 attachments → `POST /api/po-intake/webhooks/power-automate`.
- **HTML Email Handling:** `aeric/po_parser.py` adds a stdlib `HTMLParser` stripper (`strip_html`) that preserves line breaks and converts HTML table cells into pipe-separated rows so structured buyer emails parse with `0 AI tokens`.
- **Attachment-First Extraction:** Base64-decoded attachments (`.pdf`, `.csv`, `.txt`, `.png`, `.jpg`, `.jpeg`, `.webp`) are validated (10 MB cap, `%PDF` magic bytes) and parsed first; falls back to `subject + stripped body` when no attachment yields lines, and auto-fills `buyer_email` from `sender` if omitted.
- **Reliability & Security:**
  - `message_id` idempotency returns `200` (`duplicate: true`) on Power Automate retries instead of creating duplicates.
  - Optional `X-Webhook-Secret` header verified via `hmac.compare_digest` when `POWER_AUTOMATE_WEBHOOK_SECRET` is configured (`401` on missing/invalid secret; open for local demo when unset).
- **Inbox Management & Demo Endpoints (`aeric/email_inbox.py`, `aeric/router.py`):**
  - `POST /api/po-intake/webhooks/power-automate` — ingest email & extract/validate PO.
  - `GET /api/po-intake/inbox` — list grabbed emails with pending/queued counts.
  - `GET /api/po-intake/inbox/{item_id}` — fetch full item with freshly re-validated PO.
  - `POST /api/po-intake/inbox/{item_id}/mark-queued` — link submitted `order_id`.
  - `DELETE /api/po-intake/inbox/{item_id}` — dismiss/remove item.
  - `POST /api/po-intake/inbox/simulate` — fire 3 realistic demo payloads (`outlook_clean`, `outlook_typo`, `outlook_attachment`) through the same webhook pipeline.

### 3.2 Explainable Confidence Levels
- **Per-Field Provenance (`aeric/po_parser.py`):**
  - `csv` / `label`: `0.98` (high)
  - `email_header`: `0.95` (high — captured from email sender)
  - `ai`: `0.84` (medium)
  - `inferred`: `0.78` (medium — free text)
  - `ocr`: `0.76` (medium — local Tesseract scan)
  - `verified`: `1.00` (high — edited/confirmed by staff)
  - `missing` / `invalid`: `0.00` (low)
- **Per-Line Confidence (`aeric/service.py`):** Combines SKU fuzzy match confidence with quantity/price validity penalties (`× 0.7` each if invalid/missing).
- **Overall PO Confidence (`aeric/service.py`):**
  - Formula: `0.45 × header_score + 0.45 × lines_score + 0.10 × parser_score`.
  - Tiers: `high` (≥ 0.85), `medium` (0.60–0.84), `low` (< 0.60), plus a human-readable `breakdown` string.

### 3.3 Upcoming Steps 3 & 4
- **Step 3 (UI):** Inject the consistent Light/Dark Auto Email Grab Inbox strip, Power Automate Setup modal, Overall Confidence KPI card, and per-field confidence badges strictly inside `aeric/po_intake.js` (zero edits to shared HTML/CSS).
- **Step 4 (Design Docs & ERD):** Add `docs/design/aeric-6a-design-doc.md` (Group System Architecture + Mermaid ERD; Individual Use Cases, DB Schema, API Docs & Power Automate guide) and sync `docs/architecture.md`.

### 3.4 Verification Plan (Steps 1 & 2)
- `node --check aeric/po_intake.js`
- `pytest` covering clean/missing/typo confidence scoring, HTML table stripping + sender email fill, base64 CSV/PDF attachments, `message_id` deduplication, `X-Webhook-Secret` `401` enforcement, invalid attachment rejections (`400`/`415`), and full inbox lifecycle (`simulate`, `list`, `get`, `mark-queued`, `delete`, `404`).
