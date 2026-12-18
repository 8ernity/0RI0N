"""Server-generated Geniffy space identifiers and idempotency keys.

Security contract:
- Client-supplied space IDs are NEVER accepted.
- Space IDs are derived exclusively on the backend from authenticated ORION database IDs.
- Staging/development spaces are isolated from production spaces via environment prefixing.
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse

from orion_memory.schemas import MemoryScope, RepositoryIdentity, VisibilityScope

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


def normalize_repository_name(raw: str | None) -> str:
    """Returns canonical ``owner/repo`` from a repository name, URL, or SSH remote."""
    value = (raw or "").strip()
    if not value:
        return ""
    value = value.rstrip("/")
    if value.startswith("git@") and ":" in value:
        value = value.split(":", 1)[1]
    elif "://" in value:
        parsed = urlparse(value)
        value = parsed.path.lstrip("/")
    if value.endswith(".git"):
        value = value[:-4]
    parts = [p for p in value.strip("/").split("/") if p]
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    return parts[0] if parts else ""


def normalize_repository_url(raw: str | None, *, repository_name: str | None = None) -> str:
    """Returns a canonical HTTPS GitHub repository URL (never credentials/query strings)."""
    name = normalize_repository_name(repository_name or raw)
    candidate = (raw or "").strip()
    if "://" in candidate:
        parsed = urlparse(candidate)
        host = (parsed.hostname or "github.com").lower()
        path_name = normalize_repository_name(parsed.path)
        if path_name:
            return f"https://{host}/{path_name}"
    if name:
        return f"https://github.com/{name}"
    return ""


def build_project_id(
    *,
    repository_id: str | None = None,
    github_repository_id: str | int | None = None,
    repository_name: str | None = None,
) -> str:
    """Stable canonical ORION project ID for a repository.

    Prefers the immutable GitHub repository ID when available; otherwise falls back to the
    ORION repository primary key (and finally the normalized repository name). The result
    is deterministic across workspace moves and URL formatting changes.
    """
    basis: str
    if github_repository_id not in (None, ""):
        basis = f"github:{github_repository_id}"
    elif repository_id:
        basis = f"orion:{repository_id}"
    else:
        basis = f"repo:{normalize_repository_name(repository_name).lower() or 'unknown'}"
    digest = hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]
    return f"orion-project-{digest}"


def build_repository_identity(
    *,
    orion_repository_id: str,
    repository_name: str | None = None,
    repository_url: str | None = None,
    github_repository_id: str | int | None = None,
    environment: str = "staging",
    geniffy_space_id: str | None = None,
) -> RepositoryIdentity:
    """Builds the canonical identity + explicit Geniffy space mapping for a repository."""
    normalized_name = normalize_repository_name(repository_name or repository_url) or orion_repository_id
    normalized_url = normalize_repository_url(repository_url or repository_name, repository_name=normalized_name)
    space_id = (
        validate_space_id(geniffy_space_id)
        if geniffy_space_id
        else build_space_id(MemoryScope.REPOSITORY, orion_repository_id, environment=environment)
    )
    return RepositoryIdentity(
        project_id=build_project_id(
            repository_id=orion_repository_id,
            github_repository_id=github_repository_id,
            repository_name=normalized_name,
        ),
        repository_id=orion_repository_id,
        github_repository_id=str(github_repository_id) if github_repository_id is not None else None,
        repository_name=normalized_name,
        repository_url=normalized_url,
        geniffy_space_id=space_id,
        environment=(environment or "staging").lower(),
        visibility_scope=VisibilityScope.REPOSITORY,
    )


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
