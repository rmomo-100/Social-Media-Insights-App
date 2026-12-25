"""Parser registry: every module in this package that defines PARSERS is picked up automatically.

To support a new platform, add one module here exposing `PARSERS = [Parser(...), ...]`.
"""
import importlib
import pkgutil

from .base import Parser, Upload, Context  # noqa: F401


def discover() -> list:
    found = []
    for m in pkgutil.iter_modules(__path__):
        if m.name == "base":
            continue
        mod = importlib.import_module(f"{__name__}.{m.name}")
        found.extend(getattr(mod, "PARSERS", []))
    return found
