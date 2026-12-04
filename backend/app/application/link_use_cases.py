"""Use-case oriented link operations.

The HTTP layer delegates to this module instead of knowing persistence, caching,
or audit details.  The public behavior intentionally matches the original
service while giving the rewritten application a smaller, explicit boundary.
"""

import hashlib
import json
import secrets
import string
from datetime import UTC, datetime
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.contextvars import get_contextvars

from app.core.cache import allow_request, cache_delete, cache_get, cache_set
from app.core.config import get_settings
from app.core.errors import (
    ConflictError,
    DomainValidationError,
    GoneError,
    NotFoundError,
    RateLimitError,
)
from app.core.logging import logger
from app.core.observability import observed
from app.db.models import AuditEvent, ClickEvent, LinkIdempotency, LinkStatus, ShortLink
from app.schemas import LinkCreate, LinkUpdate

_ALPHABET = string.ascii_letters + string.digits
_RESERVED_ALIASES = frozenset({"api", "docs", "health", "metrics", "redoc", "openapi.json"})


class LinkApplication:
    """Coordinates link use-cases and keeps domain side effects together."""

    def __init__(self, session: AsyncSession, actor: str = "visitor") -> None:
        self.session = session
        self.actor = actor

    @observed("link.create")
    async def create(self, command: LinkCreate, idempotency_key: str | None = None) -> ShortLink:
        request_hash = _request_hash(command)
        existing = await self._idempotent_result(idempotency_key, request_hash)
        if existing is not None:
            return existing

        alias = command.custom_alias or self._new_alias()
        if alias.lower() in _RESERVED_ALIASES:
            raise DomainValidationError("The requested alias is reserved")
        duplicate = await self.session.scalar(
            select(ShortLink).where(func.lower(ShortLink.alias) == alias.lower())
        )
        if duplicate:
            raise ConflictError("Alias is already in use")

        link = ShortLink(
            alias=alias,
            target_url=str(command.target_url),
            title=command.title,
            expires_at=command.expires_at,
            redirect_type=command.redirect_type,
        )
        try:
            self.session.add(link)
            await self.session.flush()
            if idempotency_key:
                self.session.add(
                    LinkIdempotency(key=idempotency_key, request_hash=request_hash, link_id=link.id)
                )
            self._audit("link.created", link, "success")
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            retry = await self._idempotent_result(idempotency_key, request_hash)
            if retry is not None:
                return retry
            raise ConflictError("Alias or idempotency key is already in use") from None
        await self.session.refresh(link)
        await cache_delete(_cache_key(alias))
        logger.info("link.created", link_id=str(link.id), alias=alias)
        return link

    @observed("link.list")
    async def list(self, limit: int = 50, offset: int = 0) -> list[ShortLink]:
        result = await self.session.scalars(
            select(ShortLink)
            .where(ShortLink.status != LinkStatus.DELETED)
            .order_by(ShortLink.created_at.desc())
            .limit(min(limit, 100))
            .offset(offset)
        )
        return list(result)

    @observed("link.get")
    async def get(self, link_id: UUID) -> ShortLink:
        link = await self.session.get(ShortLink, link_id)
        if not link or link.status == LinkStatus.DELETED:
            raise NotFoundError("Link")
        return link

    @observed("link.update")
    async def update(self, link_id: UUID, command: LinkUpdate) -> ShortLink:
        link = await self.get(link_id)
        changes = command.model_dump(exclude_unset=True, exclude={"version"})
        if "status" in changes:
            changes["status"] = LinkStatus(changes["status"])
        result = await self.session.execute(
            update(ShortLink)
            .where(
                ShortLink.id == link_id,
                ShortLink.version == command.version,
                ShortLink.status != LinkStatus.DELETED,
            )
            .values(**changes, version=ShortLink.version + 1)
        )
        if result.rowcount != 1:
            await self.session.rollback()
            raise ConflictError("Link was changed by another request; refresh and retry")
        await self.session.refresh(link)
        self._audit("link.updated", link, "success", {"fields": sorted(changes)})
        await self.session.commit()
        await self.session.refresh(link)
        await cache_delete(_cache_key(link.alias))
        logger.info("link.updated", link_id=str(link.id), fields=list(changes))
        return link

    @observed("link.delete")
    async def delete(self, link_id: UUID) -> None:
        link = await self.get(link_id)
        await self.session.execute(
            update(ShortLink)
            .where(ShortLink.id == link_id)
            .values(status=LinkStatus.DELETED, version=ShortLink.version + 1)
        )
        await self.session.refresh(link)
        self._audit("link.deleted", link, "success")
        await self.session.commit()
        await cache_delete(_cache_key(link.alias))
        logger.info("link.deleted", link_id=str(link.id))

    @observed("link.resolve")
    async def resolve(
        self,
        alias: str,
        request_id: str,
        client_ip: str | None,
        referrer: str | None,
        user_agent: str | None,
    ) -> ShortLink:
        settings = get_settings()
        rate_key = hashlib.sha256(f"{client_ip or 'unknown'}:{alias.lower()}".encode()).hexdigest()
        if not await allow_request(f"redirect-rate:{rate_key}", settings.redirect_rate_limit):
            raise RateLimitError()

        cached = await cache_get(_cache_key(alias))
        link = await self.session.get(ShortLink, UUID(cached["id"])) if cached else None
        if link is None:
            link = await self.session.scalar(
                select(ShortLink).where(func.lower(ShortLink.alias) == alias.lower())
            )
        now = datetime.now(UTC)
        if not link or link.status != LinkStatus.ACTIVE:
            raise NotFoundError("Link")
        if link.expires_at and link.expires_at.replace(tzinfo=UTC) <= now:
            raise GoneError("This link has expired")

        await cache_set(_cache_key(alias), {"id": str(link.id)}, settings.redirect_cache_seconds)
        self.session.add(
            ClickEvent(
                link_id=link.id,
                visitor_hash=hashlib.sha256((client_ip or "").encode()).hexdigest()
                if client_ip
                else None,
                referrer_domain=urlparse(referrer).hostname if referrer else None,
                user_agent_class=hashlib.sha256((user_agent or "unknown").encode()).hexdigest()[:16],
                request_id=request_id,
            )
        )
        await self.session.execute(
            update(ShortLink).where(ShortLink.id == link.id).values(click_count=ShortLink.click_count + 1)
        )
        self._audit("link.redirected", link, "success")
        await self.session.commit()
        logger.info("link.redirected", link_id=str(link.id), alias=alias)
        return link

    @observed("link.analytics")
    async def analytics(self, link_id: UUID) -> dict:
        link = await self.get(link_id)
        rows = await self.session.execute(
            select(func.date(ClickEvent.occurred_at), func.count(ClickEvent.id))
            .where(ClickEvent.link_id == link_id)
            .group_by(func.date(ClickEvent.occurred_at))
            .order_by(func.date(ClickEvent.occurred_at))
        )
        return {
            "link_id": str(link.id),
            "total_clicks": link.click_count,
            "daily": [{"date": str(day), "clicks": count} for day, count in rows],
        }

    async def _idempotent_result(self, key: str | None, request_hash: str) -> ShortLink | None:
        if not key:
            return None
        prior = await self.session.get(LinkIdempotency, key)
        if not prior:
            return None
        if prior.request_hash != request_hash:
            raise ConflictError("This idempotency key was already used for another request")
        return await self.session.get(ShortLink, prior.link_id)

    @staticmethod
    def _new_alias() -> str:
        return "".join(secrets.choice(_ALPHABET) for _ in range(8))

    def _audit(self, action: str, link: ShortLink, outcome: str, detail: dict | None = None) -> None:
        self.session.add(
            AuditEvent(
                actor=self.actor,
                action=action,
                resource_type="link",
                resource_id=str(link.id),
                outcome=outcome,
                detail={
                    "alias": link.alias,
                    "title": link.title,
                    "status": link.status.value if isinstance(link.status, LinkStatus) else str(link.status),
                    **(detail or {}),
                },
                correlation_id=str(get_contextvars().get("correlation_id", "request")),
            )
        )


def _cache_key(alias: str) -> str:
    return f"link:{alias.lower()}"


def _request_hash(command: LinkCreate) -> str:
    payload = json.dumps(command.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()

