"""Loads app/ai/prompts.yaml: extraction prompts, Vietnamese rules and shipping fees.

Owner: Lucas (OCR & AI). The file is re-read whenever it changes on disk, so prompt edits apply
without a restart. PROMPTS_FILE points at another copy.
"""
import os
from pathlib import Path

import yaml

DEFAULT_FILE = Path(__file__).with_name("prompts.yaml")
_cache: dict = {"path": None, "mtime": None, "data": None}


def config_path() -> Path:
    return Path(os.environ.get("PROMPTS_FILE") or DEFAULT_FILE)


def load() -> dict:
    path = config_path()
    mtime = path.stat().st_mtime
    if _cache["path"] != path or _cache["mtime"] != mtime:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(data.get("prompts"), dict):
            raise ValueError(f"{path} needs a 'prompts' mapping")
        _cache.update(path=path, mtime=mtime, data=data)
    return _cache["data"]


def prompt(name: str) -> str:
    try:
        return load()["prompts"][name].strip()
    except KeyError:
        raise KeyError(f"No prompt named {name!r} in {config_path()}") from None


def section(name: str) -> dict:
    return load().get(name) or {}
