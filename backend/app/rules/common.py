"""Helpers shared by more than one rule."""


def normalize_vendor(name: str) -> str:
    """Lowercase a vendor name and collapse repeated whitespace.

    "  ACME   Corp " and "acme corp" normalize to the same string, so they are
    treated as one vendor.
    """
    return " ".join(name.lower().split())
