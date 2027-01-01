"""Delivery orders (shipping documents). Made automatically when an invoice matches its PO or a sales
order is approved; the POST below re-creates one that was deleted."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app import store
from app.routers.invoices import get_invoice
from app.services import delivery_orders, documents, shipping_pack

router = APIRouter(prefix="/api", tags=["delivery orders"])


def _all() -> list[dict]:
    return store.erp.setdefault("delivery_orders", [])


def _find(do_number: str) -> dict:
    found = next((d for d in _all() if d["do_number"] == do_number), None)
    if found is None:
        raise HTTPException(status_code=404, detail="Delivery order not found")
    return found


@router.get("/delivery-orders")
def list_delivery_orders():
    return _all()


@router.post("/invoices/{invoice_number}/delivery-order", status_code=201)
def create_delivery_order(invoice_number: str):
    """Only a matched invoice ships. Creating it again returns the one already issued."""
    invoice = get_invoice(invoice_number)  # 404 if unknown
    status = invoice["match"]["status"]
    if status != "matched":
        raise HTTPException(status_code=409, detail=f"{invoice_number} is {status}; only matched invoices can ship")
    existing = next((d for d in _all() if d["invoice_number"] == invoice_number), None)
    if existing:
        return existing
    do = delivery_orders.build(invoice, _all()) | {"source": "invoice"}
    _all().append(do)
    documents.sync_csv()
    return do


@router.get("/delivery-orders/{do_number}")
def get_delivery_order(do_number: str):
    return _find(do_number)


@router.get("/delivery-orders/{do_number}/pdf")
def delivery_order_pdf(do_number: str):
    do = _find(do_number)
    return Response(
        delivery_orders.render_pdf(do),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{do_number}.pdf"'},
    )


@router.get("/delivery-orders/{do_number}/documents/{kind}.pdf")
def shipping_document_pdf(do_number: str, kind: str):
    """One document of the pack: bill_of_lading, forwarding, packing_list or commercial_invoice."""
    do = _find(do_number)
    if kind not in shipping_pack.RENDER:
        raise HTTPException(status_code=404, detail=f"kind must be one of {', '.join(shipping_pack.KINDS)}")
    return Response(
        shipping_pack.RENDER[kind](do),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{do_number}-{kind.replace("_", "-")}.pdf"'},
    )


@router.get("/delivery-orders/{do_number}/pack.zip")
def shipping_pack_zip(do_number: str):
    """Delivery order, bill of lading, forwarding instruction, packing list, commercial invoice + manifest."""
    do = _find(do_number)
    return Response(
        shipping_pack.zip_pack(do),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{do_number}-shipping-pack.zip"'},
    )


@router.delete("/delivery-orders/{do_number}", status_code=204)
def delete_delivery_order(do_number: str):
    _all().remove(_find(do_number))
    documents.sync_csv()
