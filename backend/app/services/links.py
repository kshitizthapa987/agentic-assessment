"""Compatibility export for integrations that imported the former service path."""

from app.application.link_use_cases import LinkApplication

LinkService = LinkApplication

__all__ = ["LinkService"]
