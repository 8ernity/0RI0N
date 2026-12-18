"""Create a Geniffy key limited to one shared project space (PS-05 teammate key).

A space-limited key reads and writes only its bound space and is refused with
``out_of_scope`` for any other space. The account-scoped ``GENIFFY_API_KEY`` that
creates it must stay server-side and must never be handed to a teammate or agent.

Example (one line, from the repository root):
    .venv\\Scripts\\python.exe scripts\\create_geniffy_space_key.py --space staging_repository_<orion-repo-id> --name "OpenCode - Priya" --expires-at 2027-01-31

The new key is printed once. Store it only in the teammate's local environment
(for example as ``GENIFFY_PROJECT_MCP_KEY``); never commit it.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from geniffy import AsyncGeniffy  # noqa: E402


def _parse_expiry(value: str | None) -> date | datetime | None:
    if not value:
        return None
    text = value.strip()
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError as exc:
        raise SystemExit(f"Invalid --expires-at value {value!r}; use YYYY-MM-DD or ISO datetime.") from exc


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--space",
        required=True,
        help="Geniffy project space ID, e.g. staging_repository_<ORION repo UUID>.",
    )
    parser.add_argument(
        "--name",
        required=True,
        help="Label for the key, e.g. the teammate or coding agent that will use it.",
    )
    parser.add_argument(
        "--expires-at",
        default="2027-01-31",
        help="Date or ISO datetime when the key stops working (default: 2027-01-31).",
    )
    parser.add_argument(
        "--rpm",
        type=int,
        default=600,
        help="Requests per minute allowed for this key (default: 600, maximum: 600).",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="Account-scoped Geniffy API key (prefer GENIFFY_API_KEY env/.env; never pass on shared machines).",
    )
    return parser


async def _create_key(args: argparse.Namespace) -> int:
    account_key = args.api_key or os.environ.get("GENIFFY_API_KEY")
    if not account_key:
        raise SystemExit("GENIFFY_API_KEY is not set. Add it to the environment or .env first.")
    if not 1 <= args.rpm <= 600:
        raise SystemExit("--rpm must be between 1 and 600.")
    expires_at = _parse_expiry(args.expires_at)

    admin = AsyncGeniffy(api_key=account_key)
    try:
        created = await admin.space(args.space).keys.create(
            name=args.name,
            rpm=args.rpm,
            expires_at=expires_at,
        )
    finally:
        await admin.close()

    if not created.key:
        raise SystemExit("Geniffy did not return a newly created key.")
    print("Space-limited Geniffy key created (shown once; store it now):")
    print(f"  id:         {created.id}")
    print(f"  name:       {created.name}")
    print(f"  space:      {created.space}")
    print(f"  expires_at: {created.expires_at}")
    print(f"  key:        {created.key}")
    print("Store it in a local environment variable such as GENIFFY_PROJECT_MCP_KEY. Never commit it.")
    return 0


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    return asyncio.run(_create_key(args))


if __name__ == "__main__":
    raise SystemExit(main())
