"""api package."""

from api.dependencies import build_default_app

# Expose app directly so uvicorn can find it via api:app
app = build_default_app()

__all__ = ["app"]
