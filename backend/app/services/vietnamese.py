"""Vietnamese invoice helpers: detection, number and date formats, translation, validation.

Owner: Lucas (OCR & AI). Labels, regexes, the glossary and VAT rules live in app/ai/prompts.yaml.
"""
import re
import unicodedata
from datetime import date

from app.ai import config


def strip_accents(text: str) -> str:
    """'Số hóa đơn' -> 'So hoa don'. Keeps line breaks, so line N stays line N."""
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")


def _key(text: str | None) -> str:
    return " ".join(strip_accents(text or "").lower().split())


def is_vietnamese(text: str) -> bool:
    plain = _key(text)
    return sum(marker in plain for marker in config.section("vietnamese").get("markers", [])) >= 2


def parse_number(s: str) -> float:
    """Vietnamese format: '6.228,00' -> 6228.0, '1.000' -> 1000.0."""
    s = s.strip()
    if "," in s:
        return float(s.replace(".", "").replace(",", "."))
    return float(s.replace(".", ""))


def format_number(n: float, decimals: int = 2) -> str:
    """6228.0 -> '6.228,00'."""
    text = f"{n:,.{decimals}f}"
    return text.replace(",", "\0").replace(".", ",").replace("\0", ".")


def format_date(d: date) -> str:
    return config.section("vietnamese")["labels"]["date"].format(d=f"{d.day:02d}", m=f"{d.month:02d}", y=d.year)


# ---- translation (glossaries in prompts.yaml) ----

def to_vietnamese(english: str) -> str:
    return config.section("vietnamese").get("glossary", {}).get(english, english)


def company_vi(english: str) -> str:
    return config.section("vietnamese").get("companies", {}).get(english, english)


def _reverse(mapping: dict) -> dict:
    return {_key(vi): en for en, vi in mapping.items()}


def translate_company(vi: str | None) -> str | None:
    if not vi:
        return vi
    return _reverse(config.section("vietnamese").get("companies", {})).get(_key(vi), vi)


def translate(vi: str | None) -> tuple[str | None, bool]:
    """(English text, translated?). Exact glossary phrase first, then word-by-word."""
    if not vi:
        return vi, False
    cfg = config.section("vietnamese")
    exact = _reverse(cfg.get("glossary", {})).get(_key(vi))
    if exact:
        return exact, True
    plain = strip_accents(vi)
    if plain == vi:  # nothing Vietnamese about it
        return vi, False
    text, hit = plain, False
    for word, english in sorted(cfg.get("words", {}).items(), key=lambda kv: -len(kv[0])):
        new = re.sub(rf"\b{re.escape(word)}\b", english, text, flags=re.IGNORECASE)
        hit = hit or new != text
        text = new
    return text, hit


def translate_lines(lines: list[dict]) -> list[str]:
    """Translate descriptions in place, keeping the original as description_vi. Returns untranslated ones."""
    untranslated = []
    for line in lines:
        original = line.get("description")
        english, ok = translate(original)
        if original and english != original:
            line["description_vi"] = original
            line["description"] = english
        if original and not ok and strip_accents(original) != original:
            untranslated.append(original)
    return untranslated


# ---- validation ----

def check(draft: dict) -> list[str]:
    """Vietnam-specific problems with an extracted invoice, as readable messages."""
    cfg = config.section("vietnamese")
    problems = []
    rates = [float(r) for r in cfg.get("vat_rates", [])]
    rate = float(draft.get("tax_rate") or 0)
    if rates and not any(abs(rate - r) < 1e-6 for r in rates):
        allowed = "/".join(f"{r:.0%}" for r in rates)
        problems.append(f"VAT rate {rate:.0%} is not a Vietnamese VAT rate ({allowed})")
    code = draft.get("seller_tax_code")
    if not code:
        problems.append("No seller tax code (Mã số thuế) on the invoice")
    elif not re.match(cfg.get("tax_code_format", r"^\d{10}(-\d{3})?$"), code):
        problems.append(f"Seller tax code {code} is not 10 or 13 digits")
    return problems
