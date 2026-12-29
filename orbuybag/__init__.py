"""orbuybag | Offline, evidence-linked luxury goods assistant."""

__version__ = "0.1.0"


def create(*args, **kwargs):
    """Build a local assistant. No model, account or network access at import."""
    from .assistant import Assistant
    return Assistant(*args, **kwargs)

