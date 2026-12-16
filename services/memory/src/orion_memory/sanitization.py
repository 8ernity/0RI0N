"""Outbound secret sanitization and sensitive-content filtering for Geniffy memory.

Every payload leaving ORION for Geniffy passes through this module first.
"""

from __future__ import annotations

import re
from typing import Any

from orion_memory.schemas import SanitizationResult

_SECRET_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    # GitHub tokens
    (re.compile(r"(gh[pousr]_[A-Za-z0-9_]{20,})", re.IGNORECASE), 1),
    (re.compile(r"(github_pat_[A-Za-z0-9_]{20,})", re.IGNORECASE), 1),
    # Geniffy keys
    (re.compile(r"(gnf_[A-Za-z0-9_\-]{12,})", re.IGNORECASE), 1),
    # AI provider API keys
    (re.compile(r"(sk-ant-[A-Za-z0-9_\-]{16,})", re.IGNORECASE), 1),
    (re.compile(r"(sk-proj-[A-Za-z0-9_\-]{16,})", re.IGNORECASE), 1),
    (re.compile(r"(sk-[A-Za-z0-9_\-]{20,})", re.IGNORECASE), 1),
    (re.compile(r"(gsk_[A-Za-z0-9_\-]{16,})", re.IGNORECASE), 1),
    (re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"), 1),
    (re.compile(r"(xox[baprs]-[0-9A-Za-z\-]{10,})"), 1),
    # Cloud & payment keys
    (re.compile(r"(AKIA[0-9A-Z]{16})"), 1),
    (re.compile(r"(ASIA[0-9A-Z]{16})"), 1),
    (re.compile(r"(sk_live_[0-9A-Za-z]{16,})"), 1),
    (re.compile(r"(whsec_[0-9A-Za-z]{16,})"), 1),
    # Database / cache connection strings with credentials
    (
        re.compile(
            r"((?:postgres(?:ql)?(?:\+\w+)?|mysql(?:\+\w+)?|mongodb(?:\+srv)?|redis|rediss|amqp)://[^:/\s@]+:)([^@\s]+)(@)",
            re.IGNORECASE,
        ),
        3,
    ),
    # Auth / cookie headers
    (re.compile(r"(Bearer\s+)([A-Za-z0-9\-_\.=]{16,})", re.IGNORECASE), 2),
    (re.compile(r"(Basic\s+)([A-Za-z0-9+/=]{12,})", re.IGNORECASE), 2),
    (
        re.compile(
            r"((?:Set-Cookie|Cookie|X-Geniffy-Key|Authorization)\s*:\s*)([^\r\n;]+)",
            re.IGNORECASE,
        ),
        2,
    ),
    # PEM private keys
    (
        re.compile(
            r"(-----BEGIN [A-Z0-9\s]+PRIVATE KEY-----[\s\S]+?-----END [A-Z0-9\s]+PRIVATE KEY-----)",
            re.IGNORECASE,
        ),
        1,
    ),
    # Generic password / secret / key assignments in config or logs
    (
        re.compile(
            r'((?:password|passwd|secret|client_secret|session_secret|csrf_secret|jwt_secret|'
            r'credential_encryption_key|encryption_key|api_key|private_key|access_token|'
            r'refresh_token|auth_token|service_role_key|geniffy_api_key|webhook_secret)\s*[:=]\s*["\']?)'
            r'([^"\'\s,;]{4,})',
            re.IGNORECASE,
        ),
        2,
    ),
    # Seeded canary strings
    (re.compile(r"(ORION_TEST_CANARY_[A-Za-z0-9_]+)"), 1),
]

_ENV_DUMP_LINE_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,}=[^\s]+$", re.MULTILINE)
_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```")
_SENSITIVE_LABEL_KEY_RE = re.compile(
    r"(secret|token|password|passwd|credential|cookie|private_key|api_key|dsn|connection_string)",
    re.IGNORECASE,
)

_MAX_MEMORY_CHARS = 4000
_MAX_CODE_FENCE_LINES = 30


def sanitize_text(text: str, *, max_chars: int = _MAX_MEMORY_CHARS) -> tuple[str, int, str | None]:
    """Redacts credentials and removes bulk source/env dumps before Geniffy transmission.

    Returns `(sanitized_text, redacted_count, block_reason)`.
    """
    if not text or not text.strip():
        return "", 0, "empty_content"

    redacted_count = 0
    cleaned = text

    for pattern, group_count in _SECRET_PATTERNS:
        matches = list(pattern.finditer(cleaned))
        if matches:
            redacted_count += len(matches)
            if group_count == 3:
                cleaned = pattern.sub(r"\1[REDACTED]\3", cleaned)
            elif group_count == 2:
                cleaned = pattern.sub(r"\1[REDACTED]", cleaned)
            else:
                cleaned = pattern.sub("[REDACTED]", cleaned)

    # Detect bulk .env dumps (>= 4 ENV_VAR=val lines) and replace with notice rather than leaking raw env values.
    env_matches = _ENV_DUMP_LINE_RE.findall(cleaned)
    if len(env_matches) >= 4:
        redacted_count += len(env_matches)
        cleaned = _ENV_DUMP_LINE_RE.sub("[ENV_ENTRY_REDACTED]", cleaned)

    # Strip oversized code fences to enforce the rule against storing entire source files.
    def _trim_fence(match: re.Match[str]) -> str:
        block = match.group(0)
        lines = block.splitlines()
        if len(lines) > _MAX_CODE_FENCE_LINES:
            return "[CODE_DUMP_OMITTED_USE_SUMMARIZED_FINDINGS]"
        return block

    cleaned = _CODE_FENCE_RE.sub(_trim_fence, cleaned)

    # Trim extra whitespace and enforce bounded summary length.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 24].rstrip() + "\n...[truncated summary]"

    # Refuse completely redacted or meaningless remnants.
    non_redacted_alpha = re.sub(
        r"\[(REDACTED|ENV_ENTRY_REDACTED|CODE_DUMP_OMITTED_USE_SUMMARIZED_FINDINGS)\]",
        "",
        cleaned,
    )
    non_redacted_alpha = re.sub(
        r"\b(?:Authorization|Cookie|Set-Cookie|X-Geniffy-Key|Bearer|Basic)\b",
        "",
        non_redacted_alpha,
        flags=re.IGNORECASE,
    )
    if len(re.sub(r"\W+", "", non_redacted_alpha)) < 12:
        return "", redacted_count, "content_only_sensitive_or_trivial"

    return cleaned, redacted_count, None


def sanitize_metadata(labels: dict[str, Any] | None) -> tuple[dict[str, str], int]:
    """Sanitizes Geniffy source labels (string keys/values, zero secrets)."""
    if not labels:
        return {}, 0
    sanitized: dict[str, str] = {}
    redacted_count = 0
    for raw_key, raw_val in labels.items():
        key = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw_key).strip())[:48]
        if not key:
            continue
        if _SENSITIVE_LABEL_KEY_RE.search(key):
            redacted_count += 1
            continue
        val_str = str(raw_val or "").strip()
        for pattern, _ in _SECRET_PATTERNS:
            if pattern.search(val_str):
                redacted_count += 1
                val_str = "[REDACTED]"
                break
        if val_str:
            sanitized[key] = val_str[:120]
    return sanitized, redacted_count


def sanitize_engineering_payload(
    text: str,
    labels: dict[str, Any] | None = None,
    *,
    max_chars: int = _MAX_MEMORY_CHARS,
) -> SanitizationResult:
    """Applies full sanitization to memory text and labels prior to Geniffy upload."""
    clean_text, text_redactions, block_reason = sanitize_text(text, max_chars=max_chars)
    clean_labels, label_redactions = sanitize_metadata(labels)
    return SanitizationResult(
        text=clean_text,
        metadata=clean_labels,
        redacted_count=text_redactions + label_redactions,
        blocked=block_reason is not None,
        block_reason=block_reason,
    )
