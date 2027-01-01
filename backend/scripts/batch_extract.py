"""Extract every invoice in a folder in one run, without the server.

    cd backend
    python scripts/batch_extract.py invoices/ --out results.csv

Vietnamese invoices are detected and translated to English. Prompts and rules come from
app/ai/prompts.yaml (or PROMPTS_FILE). Nothing is added to the review queue: use the
"Upload invoice" box (several files at once) or POST /api/invoices/upload-batch for that.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.extractor import extract_invoice  # noqa: E402

SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
COLUMNS = ["file", "language", "invoice_number", "po_number", "supplier", "invoice_date", "currency",
           "lines", "tax_amount", "confidence", "note"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path, help="CSV file to write (default: print JSON)")
    args = ap.parse_args()

    files = sorted(p for p in args.folder.iterdir() if p.suffix.lower() in SUFFIXES)
    if not files:
        print(f"No PDF or image files in {args.folder}", file=sys.stderr)
        return 1
    rows = []
    for path in files:
        draft = extract_invoice(path.name, path.read_bytes())
        rows.append({"file": path.name, "language": draft.get("language", "en"), **{k: draft.get(k) for k in COLUMNS[2:]},
                     "lines": len(draft.get("lines") or [])})
        print(f"{path.name}: {draft['confidence']:.0%} - {draft['note']}", file=sys.stderr)

    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"Wrote {len(rows)} rows to {args.out}", file=sys.stderr)
    else:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
