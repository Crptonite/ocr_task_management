"""Koda: supplier invoices vs purchase orders."""
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import RedirectResponse, Response

from app import store
from app.ai.extractor import extract_invoice
from app.services.invoice_pdf import LANGUAGES, VARIANTS, invoice_from_po, render_invoice_pdf
from app.services import autofill, delivery_orders, documents, supabase_store
from app.services.matching import match_invoice

router = APIRouter(prefix="/api", tags=["invoices (Koda)"])


def find_po(po_number: str | None) -> dict | None:
    return next((po for po in store.erp["purchase_orders"] if po["po_number"] == po_number), None)


@router.get("/purchase-orders")
def list_purchase_orders():
    return store.erp["purchase_orders"]


@router.get("/invoices")
def list_invoices():
    results, seen = [], set()
    for inv in store.erp["invoices"]:
        result = match_invoice(inv, find_po(inv["po_number"]), seen)
        seen.add(inv["invoice_number"])
        total = result.get("subtotal", 0) + inv.get("tax_amount", 0)
        results.append({**inv, "total": round(total, 2), "match": result})
    return results


def sync_delivery_orders() -> list[str]:
    """An invoice that matches its purchase order goes straight to a delivery order.

    Creates one for every matched invoice that has none, and withdraws an invoice's delivery
    order once the invoice is deleted or no longer matched. Delivery orders made from approved
    sales orders are left alone. Returns the numbers created.
    """
    dos = store.erp.setdefault("delivery_orders", [])
    invoices = list_invoices()
    matched = {i["invoice_number"]: i for i in invoices if i["match"]["status"] == "matched"}
    manual = ("order", "generator")  # made from a sales order or a generated invoice: not tied to matching
    dos[:] = [d for d in dos if d.get("source") in manual or d["invoice_number"] in matched]
    shipped = {d["invoice_number"] for d in dos if d.get("source") not in manual}
    created = []
    for number, inv in matched.items():
        if number not in shipped:
            do = delivery_orders.build(inv, dos) | {"source": "invoice"}
            dos.append(do)
            created.append(do["do_number"])
    return created


@router.get("/invoices/{invoice_number}")
def get_invoice(invoice_number: str):
    for inv in list_invoices():
        if inv["invoice_number"] == invoice_number:
            return inv
    raise HTTPException(status_code=404, detail="Invoice not found")


@router.get("/invoice-variants")
def list_invoice_variants():
    return VARIANTS


@router.get("/invoice-languages")
def list_invoice_languages():
    return LANGUAGES


def _check_options(variant: str, language: str) -> None:
    if variant not in VARIANTS:
        raise HTTPException(status_code=422, detail=f"variant must be one of {', '.join(VARIANTS)}")
    if language not in LANGUAGES:
        raise HTTPException(status_code=422, detail=f"language must be one of {', '.join(LANGUAGES)}")


@router.get("/purchase-orders/{po_number}/invoice.pdf")
def generate_invoice_pdf(po_number: str, variant: str = "clean", language: str = "en"):
    """A supplier-style invoice PDF for this PO, for testing the upload flow. language=vi prints a Vietnamese VAT invoice."""
    po = find_po(po_number)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    _check_options(variant, language)
    inv = invoice_from_po(po, variant, language=language)
    return Response(
        render_invoice_pdf(inv),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{inv["invoice_number"]}.pdf"'},
    )


def find_product(sku: str) -> tuple[dict, dict] | None:
    """(purchase order, line) for the first PO that lists this SKU."""
    for po in store.erp["purchase_orders"]:
        for line in po["lines"]:
            if line["sku"] == sku:
                return po, line
    return None


@router.get("/products")
def list_products():
    """Every product on a purchase order, for the invoice product dropdown."""
    return [
        {"sku": line["sku"], "description": line["description"], "unit_price": line["unit_price"],
         "ordered_qty": line["qty"], "supplier": po["supplier"], "currency": po["currency"], "po_number": po["po_number"]}
        for po in store.erp["purchase_orders"] for line in po["lines"]
    ]


@router.get("/products/{sku}/invoice.pdf")
def generate_product_invoice_pdf(sku: str, quantity: int | None = None, variant: str = "clean", language: str = "en"):
    """Invoice PDF for one chosen product. Quantity defaults to what the PO ordered."""
    found = find_product(sku)
    if found is None:
        raise HTTPException(status_code=404, detail="Product not found")
    _check_options(variant, language)
    if quantity is not None and quantity < 1:
        raise HTTPException(status_code=422, detail="quantity must be at least 1")
    po, line = found
    single = {**po, "lines": [{**line, "qty": quantity or line["qty"]}]}
    inv = invoice_from_po(single, variant, language=language)
    inv["invoice_number"] += f"-{sku}"  # distinct from the whole-PO invoice, so it is not flagged as a duplicate
    return Response(
        render_invoice_pdf(inv),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{inv["invoice_number"]}.pdf"'},
    )


INVOICE_FIELDS = ("invoice_number", "po_number", "supplier", "invoice_date", "currency", "tax_rate", "tax_amount", "lines", "source_file")
OPTIONAL_FIELDS = ("language", "seller_tax_code")  # set on Vietnamese invoices
MAX_BATCH = 25


@router.post("/invoices/upload")
async def upload_invoice(file: UploadFile = File(...)):
    """Extract the file and add it to the review queue.

    Header fields that could not be read (invoice number, supplier, currency, date, PO number) are
    generated, and a missing PO is created from the invoice lines; both are flagged for review.
    Without any line items the upload stays a draft.
    """
    return ingest(file.filename or "upload", await file.read())


@router.post("/invoices/upload-batch")
async def upload_invoice_batch(files: list[UploadFile] = File(...)):
    """Process several invoices in one run. One bad file does not stop the others.
    A .zip is opened and every PDF / image inside it is processed; other files in it are listed as skipped."""
    from app.services.shipping_pack import unzip_documents

    items: list[tuple[str, bytes | None, str | None]] = []  # (name, content, error)
    for f in files:
        name, content = f.filename or "upload", await f.read()
        if content.startswith(b"PK\x03\x04") or name.lower().endswith(".zip"):
            try:
                items += [(f"{name}/{inner}", data, None) for inner, data in unzip_documents(content)]
            except Exception as exc:
                items.append((name, None, f"Could not open the ZIP: {exc}"))
        else:
            items.append((name, content, None))
    if len([i for i in items if i[1] is not None]) > MAX_BATCH:
        raise HTTPException(status_code=422, detail=f"At most {MAX_BATCH} files per batch")
    results = []
    for name, content, error in items:
        if error:
            results.append({"file": name, "status": "error", "error": error})
            continue
        if content is None:
            results.append({"file": name, "status": "skipped", "note": "Not a PDF or image"})
            continue
        try:
            r = ingest(name.rsplit("/", 1)[-1], content)
        except Exception as exc:  # unreadable file, storage bug: report it and carry on
            results.append({"file": name, "status": "error", "error": f"{type(exc).__name__}: {exc}"})
            continue
        inv = r["invoice"]
        results.append({
            "file": name,
            "status": "added" if inv else "draft",
            "invoice_number": inv["invoice_number"] if inv else None,
            "match": inv["match"]["status"] if inv else None,
            "language": r["draft"].get("language", "en"),
            "note": r["draft"].get("note"),
        })
    summary = {"files": len(results)}
    for r in results:
        key = r.get("match") or r["status"]
        summary[key] = summary.get(key, 0) + 1
    return {"results": results, "summary": summary}


def ingest(filename: str, content: bytes) -> dict:
    draft = extract_invoice(filename, content)
    auto_filled: list[str] = []
    if draft["confidence"] < 1:
        if not draft.get("lines"):  # header fields can be generated, line items cannot
            return {"draft": draft, "invoice": None}
        auto_filled = autofill.fill_missing(draft)
        draft["note"] += f"; auto-filled {', '.join(auto_filled)}"
    record = {k: draft[k] for k in INVOICE_FIELDS} | {k: draft[k] for k in OPTIONAL_FIELDS if draft.get(k)} \
        | {"auto_filled": auto_filled}
    autofill.create_po(record)
    saved, storage_error = False, None
    if supabase_store.enabled():  # keep the PDF and the row; a Supabase outage must not lose the upload
        path = None
        try:
            path = supabase_store.upload_file(draft["source_file"], content)
            record["file_path"] = path
            supabase_store.save_invoice(record, path)
            saved = True
        except Exception as exc:
            storage_error = str(exc)
            record.pop("file_path", None)
            if path:  # no row points at the file, so do not leave it orphaned
                try:
                    supabase_store.delete_file(path)
                except Exception:
                    pass
    store.erp["invoices"].append(record)
    sync_delivery_orders()
    documents.sync_csv()
    invoice = list_invoices()[-1]
    do = next((d["do_number"] for d in store.erp["delivery_orders"]
               if d.get("source") != "order" and d["invoice_number"] == invoice["invoice_number"]), None)
    return {"draft": draft, "invoice": invoice, "delivery_order": do, "saved": saved, "storage_error": storage_error}


@router.get("/invoices/{invoice_number}/file")
def open_invoice_file(invoice_number: str):
    """Redirects to a short-lived link for the uploaded PDF."""
    inv = next((i for i in store.erp["invoices"] if i["invoice_number"] == invoice_number), None)
    if inv is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if not inv.get("file_path"):
        raise HTTPException(status_code=404, detail="No file was stored for this invoice")
    try:
        return RedirectResponse(supabase_store.signed_url(inv["file_path"]))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not open the file: {exc}")


@router.delete("/invoices/{invoice_number}", status_code=204)
def delete_invoice(invoice_number: str):
    invoices = store.erp["invoices"]
    match = next((i for i in invoices if i["invoice_number"] == invoice_number), None)
    if match is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    invoices.remove(match)
    autofill.remove_po_for(match)
    sync_delivery_orders()  # its delivery order goes; a duplicate it blocked may now match and ship
    documents.sync_csv()
    if supabase_store.enabled() and (match.get("file_path") or match.get("source_file")):
        try:
            supabase_store.delete_invoice(invoice_number, match.get("file_path"))
        except Exception:
            pass  # the invoice is already gone from the queue; a stale row is reloaded as a duplicate at worst


@router.delete("/purchase-orders/{po_number}", status_code=204)
def delete_purchase_order(po_number: str):
    po = find_po(po_number)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    billed = [i["invoice_number"] for i in store.erp["invoices"] if i["po_number"] == po_number]
    if billed:
        raise HTTPException(status_code=409, detail=f"Delete invoice {', '.join(billed)} first")
    store.erp["purchase_orders"].remove(po)
    documents.sync_csv()
