"""Server-generated Geniffy space identifiers and idempotency keys.

Security contract:
- Client-supplied space IDs are NEVER accepted.
- Space IDs are derived exclusively on the backend from authenticated ORION database IDs.
- Staging/development spaces are isolated from production spaces via environment prefixing.
"""

from __future__ import annotations

import hashlib
import re

from orion_memory.schemas import MemoryScope

_GENIFFY_SPACE_MAX_LEN = 128
_VALID_SPACE_RE = re.compile(r"^[A-Za-z0-9+][A-Za-z0-9._@+-]{0,127}$")
_SAFE_CHAR_RE = re.compile(r"[^A-Za-z0-9._@+-]+")


def _clean_segment(raw: str) -> str:
    cleaned = _SAFE_CHAR_RE.sub("-", (raw or "").strip())
    cleaned = cleaned.strip("-.")
    if not cleaned:
        raise ValueError("Identifier cannot be empty when building memory space ID.")
    return cleaned


def build_space_id(
    scope: MemoryScope | str,
    internal_owner_id: str,
    *,
    environment: str = "staging",
) -> str:
    """Derives a deterministic, Geniffy-compliant space ID from authenticated DB IDs."""
    scope_enum = MemoryScope(scope)
    owner = _clean_segment(internal_owner_id)
    env = _clean_segment(environment.lower()) if environment else "staging"

    # Keep production clean as `user_<id>` / `workspace_<id>` / `repository_<id>`,
    # while non-production environments get `<env>_` prefix to prevent cross-env pollution.
    prefix = "" if env == "production" else f"{env}_"
    base = f"{prefix}{scope_enum.value}_{owner}"

    if len(base) > _GENIFFY_SPACE_MAX_LEN:
        digest = hashlib.sha256(base.encode("utf-8")).hexdigest()[:12]
        head_budget = _GENIFFY_SPACE_MAX_LEN - len(digest) - 1
        base = f"{base[:head_budget]}_{digest}"

    return validate_space_id(base)


def validate_space_id(space_id: str) -> str:
    """Validates a server-generated space ID against Geniffy constraints."""
    candidate = (space_id or "").strip()
    if not candidate or len(candidate) > _GENIFFY_SPACE_MAX_LEN or not _VALID_SPACE_RE.match(candidate):
        raise ValueError(f"Invalid Geniffy space ID format: {candidate!r}")
    return candidate


def build_external_id(
    scope: MemoryScope | str,
    owner_id: str,
    event_type: str,
    source_ref: str,
) -> str:
    """Produces a compact, deterministic Geniffy source external_id for idempotent updates."""
    scope_enum = MemoryScope(scope)
    raw = f"{scope_enum.value}:{owner_id}:{event_type}:{source_ref}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:24]
    clean_event = _SAFE_CHAR_RE.sub("_", event_type)[:24].strip("_") or "event"
    return f"orion_{scope_enum.value[:4]}_{clean_event}_{digest}"


def build_idempotency_key(
    scope: MemoryScope | str,
    owner_id: str,
    event_type: str,
    source_ref: str,
    content_hash: str,
) -> str:
    """Produces a unique idempotency key for PostgreSQL MemorySyncEvent deduplication."""
    scope_enum = MemoryScope(scope)
    raw = f"{scope_enum.value}:{owner_id}:{event_type}:{source_ref}:{content_hash}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
