"""Compatibility entrypoint for the existing supervisor configuration.

The canonical FastAPI application lives in ``main.py``.  Keeping this small
shim preserves the service command used by the existing environment without
changing any API routes or application behavior.
"""

from main import app

__all__ = ["app"]