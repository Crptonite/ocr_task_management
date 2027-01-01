from contextlib import asynccontextmanager
from pathlib import Path
import sys

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import database, store
from app.services import autofill, documents as documents_service, supabase_store
from app.routers import delivery_orders, documents, invoice_generator, invoice_queue, invoices, orders, planning, projects
from aeric import router as po_intake
from wesley import router as erp_bridge
from qizhi import router as three_way_match

FRONTEND_DIR = ROOT_DIR / "frontend"
AERIC_DIR = ROOT_DIR / "aeric"
WESLEY_DIR = ROOT_DIR / "wesley"
QIZHI_DIR = ROOT_DIR / "qizhi"

@asynccontextmanager
async def lifespan(_: FastAPI):
    """Load the store from the database, then bring back invoices saved through Supabase Storage."""
    print(database.init())
    if supabase_store.enabled():
        try:
            known = {i["invoice_number"] for i in store.erp["invoices"]}
            loaded = [i for i in supabase_store.load_invoices() if i["invoice_number"] not in known]
            autofill.restore(loaded)
            store.erp["invoices"].extend(loaded)
        except Exception as exc:
            print(f"Supabase invoices not loaded: {exc}")
    created = invoices.sync_delivery_orders()  # matched invoices already in the database
    if created:
        print(f"Delivery orders created for matched invoices: {', '.join(created)}")
    database.persist()
    documents_service.sync_csv()
    yield
    database.close()


app = FastAPI(title="Koda Workspace API", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],  # lets a separately hosted frontend read PDF filenames
)



@app.middleware("http")
async def save_changes(request: Request, call_next):
    """After each API call, write whatever it changed in the store to the database."""
    response = await call_next(request)
    if request.url.path.startswith("/api/") and database.active():
        try:
            await run_in_threadpool(database.persist)
        except Exception as exc:  # the change is still in memory; the next request retries the write
            print(f"Database write failed: {type(exc).__name__}: {exc}")
    return response


app.include_router(documents.router)  # combined document list + CSV
app.include_router(invoices.router)  # Koda: invoice checking
app.include_router(delivery_orders.router)  # shipping documents for matched invoices
app.include_router(invoice_generator.router)  # standalone invoice generator
app.include_router(orders.router)    # Spectra: order automation
app.include_router(po_intake.router)  # Koda 6a: PO intake & validation
app.include_router(erp_bridge.router)  # Koda 6a Part 2: SG-VN ERP bridge & price masking
app.include_router(three_way_match.router)  # Koda 6b Part 2: 3-way match, tasks & approval
app.include_router(invoice_queue.router)  # Spectra: review invoice queue for approved orders
app.include_router(projects.router)  # EM Services: project tracker
app.include_router(planning.router)  # Koda: material requirements and production priorities


@app.get("/api/health")
def health():    return {"status": "ok", "database": database.backend_name()}


# Clean URLs for the standalone pages (the .html paths keep working through the static mount).
PAGES = {
    "/receipt-generator": "receipt_invoice_generator.html",  # thermal receipt / invoice designer, for test uploads
    "/invoice-generator": "invoice-generator.html",
}


def _page(filename: str):
    def serve():
        path = FRONTEND_DIR / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Page not found")
        return FileResponse(path, media_type="text/html")
    return serve


for route, filename in PAGES.items():
    app.add_api_route(route, _page(filename), methods=["GET"], include_in_schema=False)


# Mount Aeric's 6a frontend script before the catch-all "/" static mount.
if AERIC_DIR.exists():
    app.mount("/aeric", StaticFiles(directory=AERIC_DIR), name="aeric")

# Mount Wesley's 6a Part 2 ERP Bridge frontend script before the catch-all "/" static mount.
if WESLEY_DIR.exists():
    app.mount("/wesley", StaticFiles(directory=WESLEY_DIR), name="wesley")

# Mount Qizhi's 6b Part 2 3-Way Match frontend script before the catch-all "/" static mount.
if QIZHI_DIR.exists():
    app.mount("/qizhi", StaticFiles(directory=QIZHI_DIR), name="qizhi")

# Serve the static frontend at / (keep this last so /api routes win).
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
