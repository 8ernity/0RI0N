"""Renames old chats that still copy the first user message.

New chats are named by the model when they start. Chats created before that
change keep the old first-line title until this script rewrites them.

Usage:
    python scripts/rename_legacy_chat_titles.py            # show the changes
    python scripts/rename_legacy_chat_titles.py --apply    # write the changes
    python scripts/rename_legacy_chat_titles.py --apply --no-model   # heuristic names only
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "services" / "api" / "src"))
sys.path.insert(0, str(REPO_ROOT / "services" / "orchestrator" / "src"))
sys.path.insert(0, str(REPO_ROOT / "services" / "memory" / "src"))
sys.path.insert(0, str(REPO_ROOT / "services" / "worker" / "src"))
sys.path.insert(0, str(REPO_ROOT / "services" / "contracts" / "src"))

from orion_api.config import get_settings  # noqa: E402
from orion_api.db.models import Message, Session  # noqa: E402
from orion_api.db.session import get_session_maker  # noqa: E402
from orion_api.services.provider_credentials import load_workspace_provider_credentials  # noqa: E402
from orion_orchestrator.agent_runtime import AgentExecutionRuntime, is_casual_greeting_prompt  # noqa: E402
from orion_orchestrator.chat_titles import fallback_chat_title, title_was_auto_generated  # noqa: E402
from orion_orchestrator.providers.scoped import build_workspace_registry  # noqa: E402
from sqlalchemy import select  # noqa: E402


async def _runtime_for(workspace_id: str, db, cache: dict[str, AgentExecutionRuntime]) -> AgentExecutionRuntime:
    if workspace_id in cache:
        return cache[workspace_id]
    credentials = await load_workspace_provider_credentials(db, workspace_id)
    settings = get_settings()
    allow_env = settings.app_env in ("development", "test")
    if not credentials and allow_env:
        from orion_orchestrator.providers.registry import get_provider_registry

        registry = get_provider_registry()
    else:
        registry = build_workspace_registry(credentials)
    runtime = AgentExecutionRuntime(registry=registry, allow_env_fallback=allow_env)
    cache[workspace_id] = runtime
    return runtime


async def main(apply: bool, use_model: bool) -> None:
    maker = get_session_maker()
    changed = 0
    checked = 0
    cache: dict[str, AgentExecutionRuntime] = {}
    async with maker() as db:
        sessions = (await db.execute(select(Session).order_by(Session.created_at))).scalars().all()
        for session in sessions:
            checked += 1
            messages = (
                await db.execute(
                    select(Message).where(Message.session_id == session.id).order_by(Message.created_at)
                )
            ).scalars().all()
            first_user = next((m.content or "" for m in messages if m.role == "user" and (m.content or "").strip()), "")
            if not first_user:
                # Continued and handoff chats can start with the assistant reply.
                first_user = next((m.content or "" for m in messages if (m.content or "").strip()), "")
            if not first_user:
                continue
            first_reply = next(
                (m.content or "" for m in messages if m.role == "assistant" and (m.content or "").strip()), ""
            )
            later_user = [
                (m.content or "").strip()
                for m in messages
                if m.role == "user" and (m.content or "").strip() and (m.content or "").strip() != first_user
            ][:2]
            looks_old = (
                title_was_auto_generated(session.title, first_user)
                or session.title == fallback_chat_title(first_user)
                or bool(re.match(r".*\s\(\d+\)$", session.title or ""))
            )
            if not looks_old:
                continue
            new_title = fallback_chat_title(first_user)
            if use_model and not is_casual_greeting_prompt(first_user):
                # Later requests show what the chat is really about; a greeting does not.
                context_prompt = first_user
                if later_user:
                    context_prompt = first_user + "\n\nLater requests:\n" + "\n".join(later_user)
                try:
                    runtime = await _runtime_for(session.workspace_id, db, cache)
                    generated = await runtime.propose_chat_title(
                        user_prompt=context_prompt,
                        assistant_reply=first_reply,
                        model=session.model,
                        timeout_s=15.0,
                    )
                    if generated:
                        new_title = generated
                except Exception as exc:  # noqa: BLE001 - keep the heuristic name
                    print(f"  model name skipped for {session.id[:8]}: {type(exc).__name__}")
            new_title = new_title[:255]
            if new_title == session.title or not new_title:
                continue
            print(f"{session.id[:8]}  {session.title!r}  ->  {new_title!r}")
            changed += 1
            if apply:
                session.title = new_title
        if apply:
            await db.commit()
    print(f"\n{changed} of {checked} chats would be renamed" + ("" if apply else " (dry run, use --apply)"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write the new titles")
    parser.add_argument("--no-model", action="store_true", help="use only the local naming rules")
    args = parser.parse_args()
    asyncio.run(main(args.apply, not args.no_model))
