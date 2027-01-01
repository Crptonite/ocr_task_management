# Project Design Document — Koda AI Operations Workspace (6a Part 1)

**Author:** Aeric (Team Lead · Branch `aeric`)  
**Module:** Problem Statement 6a (Part 1) — Customer Purchase Order (PO) Intake, Auto Email Grabbing, Confidence Scoring & Validation  
**Course:** IT2134 IT Innovation Project (SCCCI × NYP) — Week 13 Technical Review & Final Submission

---

## 1. Group Component — System Architecture Diagram

```mermaid
flowchart TB
    subgraph Channels["Inbound Buyer & Staff Channels"]
        EMAIL["Buyer Email (Outlook / Gmail)"]
        PA["Microsoft Power Automate<br/>When a new email arrives (V3)<br/>→ HTTP POST (JSON + Base64 Attachment)"]
        UPLOAD["Manual Upload / Paste<br/>PDF, CSV, TXT, Free-Text"]
        CAM["Camera Scan<br/>Physical PO Photo"]
    end

    subgraph Backend["FastAPI Unified Backend (backend/app/main.py)"]
        AERIC["6a Part 1 · aeric/<br/>PO Intake, Email Webhook,<br/>Confidence Scoring & Fuzzy SKU"]
        ORDERS["Shared Order Queue<br/>backend/app/routers/orders.py"]
        WESLEY["6a Part 2 · wesley/<br/>SG-VN ERP Bridge & Price Masking"]
        LUCAS["6b Part 1 · backend/app/ai + invoices<br/>Invoice OCR & PDF Generator"]
        QIZHI["6b Part 2 · qizhi/<br/>3-Way Match & Audit Chain"]
    end

    subgraph Persistence["Storage & Persistence"]
        DB["SQLite (backend/koda.db) /<br/>Supabase Postgres (workspace schema)"]
        INBOX["aeric/email_inbox.py<br/>Captured Email Inbox Store"]
        SUPA["Supabase Storage<br/>(Optional Uploaded Files)"]
        CSV["documents.csv Mirror<br/>(Orders + Invoices)"]
        AUDIT["qizhi/store.py<br/>SHA-256 Hash-Chained Audit Log"]
    end

    EMAIL --> PA
    PA -->|"POST /webhooks/power-automate"| AERIC
    UPLOAD --> AERIC
    CAM --> AERIC
    AERIC <--> INBOX
    AERIC -->|"POST /submit (409 Guard)"| ORDERS
    ORDERS --> WESLEY
    ORDERS --> LUCAS
    LUCAS --> QIZHI
    ORDERS <--> DB
    LUCAS <--> DB
    LUCAS --> SUPA
    ORDERS --> CSV
    LUCAS --> CSV
    QIZHI --> AUDIT
```

### Team Ownership Summary

| Stage | Owner | Package / Module | Core Responsibility |
| --- | --- | --- | --- |
| **6a Part 1 — PO Intake** | **Aeric** | `aeric/` (`router.py`, `service.py`, `po_parser.py`, `email_inbox.py`, `po_intake.js`) | Multi-format PO parsing, Power Automate auto email grabbing, explainable confidence scoring, fuzzy SKU matching, clarification email draft |
| **6a Part 2 — SG–VN ERP Bridge** | Wesley | `wesley/` | SG HQ vs Vietnam Factory transfer-price masking, unmapped SKU resolution, rush advisor, Dual Navision 2013 CSV/PDF export |
| **6b Part 1 — Invoice OCR & Gen** | Lucas | `backend/app/ai/`, `invoices.py`, `invoice_generator.py`, `scanner.js` | PDF/scan invoice extraction, camera scanner, Review Queue, multi-invoice & receipt test generators |
| **6b Part 2 — 3-Way Match** | Qizhi | `qizhi/` | Invoice vs PO vs POS receipt diff matrix, rule/AI task suggester, segregation-of-duties approval, SHA-256 audit chain |

---

## 2. Group Component — Entity Relationship (ER) Diagram

Covers every SQLAlchemy table in `backend/app/models.py` plus Aeric's `EMAIL_INBOX_ITEMS` collection (`aeric/email_inbox.py`).

```mermaid
erDiagram
    EMAIL_INBOX_ITEMS {
        string id PK "eml-N"
        string message_id UK "Idempotency key"
        string sender
        string subject
        string received_at
        string received_source "power_automate | simulated"
        string attachment_name
        int attachment_count
        string status "pending_review | queued"
        string linked_order_id FK "ORDERS.id (nullable)"
        json result "po, fields, lines, confidence, meta"
    }
    ORDERS {
        int pk PK
        int position
        string id UK "ord-N"
        string order_number
        string transaction_id
        string type "sales | purchase"
        string counterparty
        string order_date
        string delivery_date
        string currency
        float total
        string status "extracted | approved | rejected"
        string source_file
        json lines
        json extra "approval, invoice draft, history"
    }
    CATALOG_ITEMS {
        int pk PK
        int position
        string sku UK
        string name
        float unit_price
        json extra
    }
    PURCHASE_ORDERS {
        int pk PK
        int position
        string po_number UK
        string supplier
        string currency
        bool auto_created
        string source_invoice
        json lines
        json extra
    }
    SUPPLIER_INVOICES {
        int pk PK
        int position
        string invoice_number
        string po_number FK "PURCHASE_ORDERS.po_number"
        string supplier
        string invoice_date
        string currency
        float tax_rate
        float tax_amount
        json lines
        string source_file
        string file_path
        json auto_filled
        json extra
    }
    MEMBERS {
        int pk PK
        int position
        string name UK
        json extra
    }
    PROJECTS {
        int pk PK
        int position
        string id UK "prj-N"
        string name
        string site
        string owner
        text brief
        string start_date
        string due_date
        json extra
    }
    TASKS {
        int pk PK
        int position
        string id UK "tsk-N"
        string project_id FK "PROJECTS.id"
        string title
        string owner
        string due_date
        string status "todo | in_progress | done"
        json extra
    }
    PRODUCTS {
        int pk PK
        int position
        string sku UK
        string name
        json bom "material_sku -> qty per unit"
        json extra
    }
    MATERIALS {
        int pk PK
        int position
        string sku UK
        string name
        float on_hand
        string unit
        json extra
    }
    INBOUND_DELIVERIES {
        int pk PK
        int position
        string po_number
        string sku FK "MATERIALS.sku"
        float qty
        string eta
        json extra
    }
    DEMAND {
        int pk PK
        int position
        string order_number
        string customer
        string product FK "PRODUCTS.sku"
        float quantity
        string due_date
        json extra
    }

    EMAIL_INBOX_ITEMS ||--o| ORDERS : "queued as"
    CATALOG_ITEMS ||--o{ ORDERS : "validates SKUs in"
    PURCHASE_ORDERS ||--o{ SUPPLIER_INVOICES : "matched against"
    PROJECTS ||--o{ TASKS : "tracks"
    MEMBERS ||--o{ TASKS : "assigned to"
    MATERIALS ||--o{ INBOUND_DELIVERIES : "replenishes"
    PRODUCTS ||--o{ DEMAND : "ordered by"
```

---

## 3. Individual Component — Use Cases (Aeric · 6a Part 1)

| ID | Use Case | Primary Actor | Trigger |
| --- | --- | --- | --- |
| **UC-01** | Upload / Paste Multi-Format Customer PO | Order Desk Staff | Staff drops PDF/CSV/TXT or pastes text |
| **UC-02** | Capture Physical PO via Camera Scan | Order Desk Staff | Staff clicks **Scan with Camera** |
| **UC-03** | Auto-Grab Customer PO Email via Power Automate | Microsoft Power Automate | Buyer sends PO email to Outlook/Gmail |
| **UC-04** | Confidence-Guided Inline Review & 1-Click SKU Fix | Order Desk Staff | PO loads with flags or medium/low confidence |
| **UC-05** | Generate 1-Click Buyer Clarification Email | Order Desk Staff | Missing port/date or SKU mismatch detected |
| **UC-06** | Submit Verified PO to Order Queue (`409` Guard) | Order Desk Staff | Staff clicks **Send to Order Queue** |

### Detailed Use Case Specifications

- **UC-01: Upload / Paste Multi-Format Customer PO**
  - **Preconditions:** Staff is on `#orders/intake`.
  - **Main Flow:** (1) Staff selects a demo sample, drops a PDF/CSV/TXT file, or pastes text. (2) Backend validates file extension, size (≤ 10 MB), and `%PDF` magic bytes. (3) `po_parser.parse_po()` runs deterministic rules first (`0 AI tokens`), falling back to OpenAI only if headers/lines are missing. (4) `service.validate_po()` checks required fields, fuzzy-matches every SKU against `catalog_items`, and computes explainable confidence scores. (5) UI renders KPI cards, Extraction Confidence bar, per-field badges, and editable table.
  - **Error Flows:** Unsupported extension / fake PDF → `415`; empty file or no text → `400`; file > 10 MB or text > 100k chars → `413`.
  - **Postconditions:** Parsed PO is ready for review inside `#intake-workspace`.

- **UC-02: Capture Physical PO via Camera Scan**
  - **Preconditions:** Device camera or uploaded image (PNG/JPG/WEBP) is available.
  - **Main Flow:** (1) Staff clicks **Scan with Camera** (`window.Scanner.open()`). (2) Captured image posts to `POST /api/po-intake`. (3) `_try_ocr_image()` runs local Tesseract OCR first (`0 AI tokens`, provenance `"ocr"` = `76%`); if unreadable and `OPENAI_API_KEY` is configured, falls back to OpenAI Vision (`"ai"` = `84%`). (4) Extracted PO loads into the editor.
  - **Error Flows:** Missing OCR & API key → parser note prompts staff to fill highlighted fields manually.

- **UC-03: Auto-Grab Customer PO Email via Microsoft Power Automate**
  - **Preconditions:** Power Automate flow is configured (or staff triggers **+ Simulate Email**).
  - **Main Flow:** (1) Power Automate sends HTTP `POST` to `/api/po-intake/webhooks/power-automate` with `sender`, `subject`, `body` (plain or HTML), `received_at`, `message_id`, and optional base64 `attachments`. (2) Optional `X-Webhook-Secret` is verified via `hmac.compare_digest`. (3) Duplicate `message_id` returns `200` (`duplicate: true`). (4) Supported attachments are decoded and parsed first; otherwise HTML `body` is stripped (converting HTML tables to pipe rows) and parsed. (5) Missing `buyer_email` auto-fills from `sender` (`"email_header"` = `95%`). (6) Item is saved in `EMAIL_INBOX_ITEMS` and auto-appears in the UI inbox (10 s poll).
  - **Error Flows:** Bad/missing secret (when env var is set) → `401`; empty email → `400`; invalid base64 → `400`; disallowed attachment / fake PDF → `415`; body > 100k chars or attachment > 10 MB → `413`.

- **UC-04: Confidence-Guided Inline Review & 1-Click Fuzzy SKU Fix**
  - **Preconditions:** PO is loaded in `#intake-workspace`.
  - **Main Flow:** (1) Staff reviews the **Extraction Confidence** bar and per-field confidence badges (`High` ≥ 85%, `Medium` 60–84%, `Low` < 60%). (2) Staff edits missing/incorrect fields directly; live `POST /api/po-intake/validate` upgrades edited fields to `100% (Verified by staff)`. (3) For 1-character SKU typos (Levenshtein distance 1), staff clicks **Accept `<SKU>`**, immediately raising line confidence to `100%` and clearing the error.

- **UC-05: Generate 1-Click Buyer Clarification Email**
  - **Preconditions:** PO has one or more flagged fields or SKU mismatches (or staff wants confirmation).
  - **Main Flow:** (1) Staff clicks **Draft Buyer Clarification Email**. (2) `POST /api/po-intake/email` builds an exact list of missing fields and suggested SKUs (deterministic template, optional LLM tone polish). (3) Modal offers editable `To`/`Subject`/`Message`, **Copy Email**, and **Open in Mail App** (`mailto:`).

- **UC-06: Submit Verified PO to Order Queue (`409` Guard)**
  - **Preconditions:** Zero blocking errors (`can_submit === true`).
  - **Main Flow:** (1) Staff clicks **Send to Order Queue**. (2) `POST /api/po-intake/submit` re-validates server-side; creates an `Order` (`status: "extracted"`) and mirrors `documents.csv`. (3) If opened from the Auto Email Grab Inbox, calls `POST /api/po-intake/inbox/{id}/mark-queued` to link `order_id`. (4) UI switches to `#orders/queue` for handoff to Wesley's 6a Part 2 ERP Bridge.
  - **Error Flows:** Any remaining error triggers `409 Conflict` listing up to 4 errors.

---

## 4. Individual Component — Database Schema (6a Part 1)

### `orders` (SQLAlchemy `backend/app/models.py`)

| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `pk` | `INTEGER` | PK, Auto Increment | Internal surrogate key |
| `position` | `INTEGER` | INDEX | Preserves UI display ordering |
| `id` | `VARCHAR` | UNIQUE, INDEX | Business ID (`ord-1`, `ord-2`, ...) |
| `order_number` | `VARCHAR` | INDEX, Nullable | Customer PO number (e.g. `PB-2026-44718`) |
| `transaction_id` | `VARCHAR` | Nullable | Cross-module transaction reference (`TXN-00001`) |
| `type` | `VARCHAR` | Nullable | `"sales"` or `"purchase"` |
| `counterparty` | `VARCHAR` | Nullable | Buyer or supplier name |
| `order_date` | `VARCHAR` | Nullable | ISO date (`YYYY-MM-DD`) |
| `delivery_date` | `VARCHAR` | Nullable | ISO date (`YYYY-MM-DD`) |
| `currency` | `VARCHAR` | Nullable | 3-letter ISO 4217 code |
| `total` | `FLOAT` | Nullable | Sum of line amounts |
| `status` | `VARCHAR` | INDEX | `"extracted"`, `"approved"`, or `"rejected"` |
| `source_file` | `VARCHAR` | Nullable | e.g. `"PO intake · west_elm.csv"` |
| `lines` | `JSON` | Default `[]` | Array of `{ sku, description, quantity, unit_price, amount }` |
| `extra` | `JSON` | Default `{}` | `port`, `buyer_email`, `created_by`, `created_at`, `status_history`, `approval` |

### `catalog_items` (SQLAlchemy `backend/app/models.py`)

| Column | Type | Constraints | Description |
| --- | --- | --- | --- |
| `pk` | `INTEGER` | PK, Auto Increment | Internal surrogate key |
| `position` | `INTEGER` | INDEX | Display ordering |
| `sku` | `VARCHAR` | UNIQUE, INDEX | Canonical Product Code (e.g. `KD-CH-2047`) |
| `name` | `VARCHAR` | NOT NULL | Product description |
| `unit_price` | `FLOAT` | NOT NULL | Catalogue list price |
| `extra` | `JSON` | Default `{}` | Additional metadata |

### `email_inbox_items` (In-Memory Store `aeric/email_inbox.py`)

> Kept self-contained inside `aeric/` to respect the team folder lock on `backend/app/models.py`.

| Field | Type | Constraints | Description |
| --- | --- | --- | --- |
| `id` | `STRING` | PK | `eml-1`, `eml-2`, ... |
| `message_id` | `STRING` | UNIQUE (nullable) | Power Automate deduplication ID |
| `sender` | `STRING` | NOT NULL | Email `From` header |
| `subject` | `STRING` | NOT NULL | Email subject line |
| `received_at` | `STRING` | NOT NULL | ISO 8601 timestamp |
| `received_source` | `STRING` | NOT NULL | `"power_automate"` or `"simulated"` |
| `attachment_name` | `STRING` | Nullable | Primary attachment filename used for extraction |
| `attachment_count` | `INTEGER` | Default `0` | Total attachments decoded |
| `status` | `STRING` | NOT NULL | `"pending_review"` or `"queued"` |
| `linked_order_id` | `STRING` | FK → `orders.id` (nullable) | Set when queued via `/mark-queued` |
| `preview` | `STRING` | Nullable | First 160 chars of stripped body / attachment note |
| `result` | `JSON` | NOT NULL | Full validated payload (`po`, `fields`, `lines`, `confidence`, `issues`, `summary`, `meta`) |

---

## 5. Individual Component — API Documentation (`/api/po-intake`)

| Method | Endpoint | Success | Description |
| --- | --- | --- | --- |
| `GET` | `/api/po-intake/samples` | `200` | List 5 built-in demo POs (`clean`, `missing`, `typo`, `email`, `csv`) |
| `POST` | `/api/po-intake` | `200` | Multipart upload (`file`) or form text (`text`) → parse, validate & score confidence |
| `POST` | `/api/po-intake/validate` | `200` | Re-validate inline-edited PO (`method="manual"`, upgrades edited fields to `100%`) |
| `POST` | `/api/po-intake/email` | `200` | Generate buyer clarification email draft (`mailto:` + template/AI body) |
| `POST` | `/api/po-intake/submit` | `201` | Queue verified PO into `orders` (`409` if any blocking error remains) |
| `POST` | `/api/po-intake/webhooks/power-automate` | `201` / `200` | Ingest Power Automate email JSON + base64 attachments (`200` on duplicate `message_id`) |
| `GET` | `/api/po-intake/inbox` | `200` | List captured emails, `counts`, `webhook_secret_configured`, and demo `scenarios` |
| `POST` | `/api/po-intake/inbox/simulate` | `201` | Run a realistic simulated Power Automate payload through the real webhook pipeline |
| `GET` | `/api/po-intake/inbox/{item_id}` | `200` | Return full inbox item with freshly re-validated PO |
| `POST` | `/api/po-intake/inbox/{item_id}/mark-queued` | `200` | Mark inbox item `queued` and link `order_id` |
| `DELETE` | `/api/po-intake/inbox/{item_id}` | `200` | Dismiss / delete an inbox item |

### Sample Webhook Request (`POST /api/po-intake/webhooks/power-automate`)

```json
{
  "from": "Pottery Barn Sourcing <sourcing@potterybarn.example>",
  "subject": "PO PB-2026-44718",
  "message_id": "AAMkAGI2T...",
  "received_at": "2027-01-01T08:00:00Z",
  "body": "<html><body><p>PO Number: PB-2026-44718</p>...</body></html>",
  "attachments": [
    {
      "name": "west_elm_po.csv",
      "content_type": "text/csv",
      "content_bytes": "UE8gTnVtYmVyLFdFLTU1MDIx..."
    }
  ]
}
```

### Sample Confidence Object (Returned by `/`, `/validate`, `/webhooks/power-automate`, `/inbox/{id}`)

```json
{
  "overall": 0.99,
  "tier": "high",
  "header_score": 0.98,
  "lines_score": 1.0,
  "parser_score": 0.98,
  "breakdown": "5/5 required fields · 5/5 exact SKUs · rules parser"
}
```

### Error Code Matrix

| Status | Meaning | Example Trigger |
| --- | --- | --- |
| `400` | Bad Request | Empty file, missing text, empty email, invalid base64, unknown simulate scenario |
| `401` | Unauthorized | Missing or invalid `X-Webhook-Secret` when `POWER_AUTOMATE_WEBHOOK_SECRET` is set |
| `404` | Not Found | Unknown `item_id` on `/inbox/{item_id}`, `/mark-queued`, or `DELETE` |
| `409` | Conflict | `POST /submit` attempted while missing fields or SKU mismatches remain |
| `413` | Payload Too Large | File/attachment > 10 MB, pasted text or email body > 100,000 chars |
| `415` | Unsupported Media Type | Disallowed file extension (e.g. `.exe`) or `.pdf` without `%PDF` magic bytes |

---

## 6. Confidence Scoring Formula & Technical Trade-Offs (Q&A Notes)

$$\text{overall} = 0.45 \times \text{header\_score} + 0.45 \times \text{lines\_score} + 0.10 \times \text{parser\_score}$$

- **Provenance scores (`header_score`):** `csv` / `label` = `0.98`, `email_header` = `0.95`, `ai` = `0.84`, `inferred` = `0.78`, `ocr` = `0.76`, `verified` (staff edit) = `1.00`, `missing` / `invalid` = `0.00`.
- **Line scores (`lines_score`):** SKU fuzzy-match confidence multiplied by `0.7` if quantity is invalid and `0.7` if unit price is invalid.
- **Parser reliability (`parser_score`):** `manual` = `1.00`, `rules` = `0.98`, `hybrid` = `0.86`, `ai` = `0.82`, `ocr` = `0.78`.
- **Why rules-first + optional AI?** Structured CSVs, PDFs, and HTML email tables parse deterministically in ~1 ms with **0 AI tokens**, eliminating hallucinated SKUs and minimizing API spend; LLM Vision/Structured Outputs only activate on messy/handwritten inputs.
- **Security controls:** 10 MB caps, `%PDF` magic-byte verification, `hmac.compare_digest` constant-time webhook secret check, `message_id` idempotency, Pydantic field bounds, and `esc()` HTML escaping across the frontend.
