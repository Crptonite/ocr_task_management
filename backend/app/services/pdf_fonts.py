"""A Unicode font for PDFs with Vietnamese text.

fpdf2's built-in Helvetica only covers Latin-1, so "Hóa đơn" would fail. This looks for a TrueType
font that has Vietnamese glyphs; drop one into backend/app/fonts/ (Regular.ttf + Bold.ttf, e.g.
DejaVuSans or Noto Sans) to ship it with the app, or set PDF_FONT / PDF_FONT_BOLD. With no font
found, text is printed without accents ("Hoa don"); the extractor reads both forms.
"""
import os
from pathlib import Path

from fpdf import FPDF

from app.services.vietnamese import strip_accents

FONTS_DIR = Path(__file__).resolve().parents[1] / "fonts"
CANDIDATES = [  # (regular, bold)
    (FONTS_DIR / "Regular.ttf", FONTS_DIR / "Bold.ttf"),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
    (Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf")),
    (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
    (Path("/System/Library/Fonts/Supplemental/Arial.ttf"), Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")),
]


def find_font() -> tuple[Path, Path] | None:
    env = os.environ.get("PDF_FONT")
    pairs = [(Path(env), Path(os.environ.get("PDF_FONT_BOLD") or env))] if env else []
    for regular, bold in pairs + CANDIDATES:
        if regular.is_file():
            return regular, bold if bold.is_file() else regular
    return None


def unicode_pdf() -> tuple[FPDF, str, callable]:
    """(pdf, font family, text filter). Pass every string through the filter before printing it."""
    pdf = FPDF(format="A4")
    font = find_font()
    if font:
        pdf.add_font("Body", "", str(font[0]))
        pdf.add_font("Body", "B", str(font[1]))
        return pdf, "Body", lambda s: str(s)
    return pdf, "Helvetica", lambda s: strip_accents(str(s)).encode("latin-1", "replace").decode("latin-1")
