"""Finds every BrokerParser defined in the wfnorm.parsers package."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from functools import cache

from wfnorm import parsers
from wfnorm.parsers.base import BrokerParser


@cache
def all_parsers() -> tuple[BrokerParser, ...]:
    """One instance of each parser, sorted by display name."""
    found: dict[str, BrokerParser] = {}
    for info in pkgutil.iter_modules(parsers.__path__):
        if info.name.startswith("_") or info.name == "base":
            continue
        module = importlib.import_module(f"{parsers.__name__}.{info.name}")
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(cls, BrokerParser)
                and cls.__module__ == module.__name__
                and not inspect.isabstract(cls)
            ):
                if cls.name in found:
                    raise RuntimeError(f"two parsers are both named {cls.name!r}")
                found[cls.name] = cls()
    return tuple(sorted(found.values(), key=lambda parser: parser.name.lower()))


def get_parser(name: str) -> BrokerParser:
    for parser in all_parsers():
        if parser.name.lower() == name.strip().lower():
            return parser
    known = ", ".join(parser.name for parser in all_parsers()) or "none installed"
    raise KeyError(f"unknown broker {name!r} (available: {known})")
