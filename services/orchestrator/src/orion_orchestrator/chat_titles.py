"""Short, contextual names for chat sessions.

The first user message is often a greeting, a long explanation, or a code dump.
The history list needs a name that says what the chat is about in a few words.
The model writes the name; the helpers here build the request and clean the answer,
and they give a good name when the model is unavailable.
"""

from __future__ import annotations

import re

MAX_TITLE_CHARS = 60
MAX_TITLE_WORDS = 10

TITLE_SYSTEM_PROMPT = (
    "You name chat conversations. Read the exchange and reply with one short title. "
    "Rules: 3 to 6 words; at most 55 characters; sentence case; no quotes, backticks, "
    "markdown, emojis, or closing period; do not use the words chat, conversation, user, "
    "request, help, or task; never start with Analyzing, Assisting, Helping, or Working; "
    "name the concrete subject, feature, or file; keep the exact names of files, tools, "
    "and products as the user wrote them. Reply with the title only."
)

# Words that make a cut title sound unfinished.
_TRAILING_FILLERS = {
    "and",
    "or",
    "with",
    "for",
    "to",
    "of",
    "in",
    "on",
    "at",
    "by",
    "from",
    "the",
    "a",
    "an",
    "that",
    "which",
    "then",
    "please",
}

_PLACEHOLDER_TITLES = {
    "",
    "new session",
    "new chat",
    "chat",
    "new task",
    "untitled",
    "untitled chat",
    "conversation",
    "image",
    "casual greeting",
    "shared an image",
}

# Polite or conversational openers that carry no subject.
_FILLER_PREFIXES = (
    "hi",
    "hello",
    "hey",
    "hiya",
    "yo",
    "good morning",
    "good afternoon",
    "good evening",
    "orion",
    "please",
    "kindly",
    "work on",
    "work on task",
    "can you",
    "could you",
    "would you",
    "will you",
    "can u",
    "i need you to",
    "i want you to",
    "i would like you to",
    "i'd like you to",
    "help me to",
    "help me",
    "please help me",
    "i need to",
    "i want to",
    "let's",
    "lets",
    "ok",
    "okay",
    "so",
    "now",
)

_TITLE_LABEL_RE = re.compile(r"^(?:chat\s+title|conversation\s+title|title)\s*[:\-]\s*", re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_WHITESPACE_RE = re.compile(r"\s+")
_QUOTES = "\"'`*#“”‘’ \t"


def fallback_chat_title(prompt: str, *, has_images: bool = False) -> str:
    """Builds a usable title without a model call."""
    text = _CODE_FENCE_RE.sub(" ", prompt or "").strip()
    if not text:
        return "Shared an image" if has_images else "New chat"

    trimmed = True
    while trimmed and text:
        trimmed = False
        lowered = text.lower()
        for prefix in _FILLER_PREFIXES:
            if lowered == prefix or lowered == prefix + "!":
                text = ""
                trimmed = True
                break
            if re.match(rf"^{re.escape(prefix)}[\s,.:;!?\-]", lowered):
                text = text[len(prefix) :].lstrip(" ,.:;!?-\t")
                trimmed = True
                break

    # Keep the words inside inline code: they are often the file or task name.
    text = re.sub(r"`([^`]*)`", r"\1", text)
    if not text:
        return "Casual greeting"

    # Keep the first line or sentence only; a long dump makes a bad label.
    first_sentence = re.split(r"\s*\n+\s*|(?<=[.!?])\s+", text.strip())[0]
    candidate = _WHITESPACE_RE.sub(" ", first_sentence).strip().rstrip(" .,:;!?-–—")
    words = candidate.split(" ")
    if len(words) > MAX_TITLE_WORDS:
        candidate = " ".join(words[:MAX_TITLE_WORDS])
    if len(candidate) > MAX_TITLE_CHARS:
        candidate = candidate[:MAX_TITLE_CHARS].rsplit(" ", 1)[0] or candidate[:MAX_TITLE_CHARS]
    # A title that stops on "and" or "the" reads as broken.
    while True:
        words = candidate.split(" ")
        if len(words) > 1 and words[-1].rstrip(".,:;!?-–—").lower() in _TRAILING_FILLERS:
            candidate = " ".join(words[:-1])
            continue
        break
    candidate = candidate.strip(_QUOTES)
    if not candidate:
        return "Shared an image" if has_images else "New chat"
    return candidate[:1].upper() + candidate[1:]


def clean_generated_title(raw: str) -> str:
    """Accepts a model answer only if it looks like a real title."""
    if not raw:
        return ""
    line = next((item.strip() for item in raw.strip().splitlines() if item.strip()), "")
    line = _TITLE_LABEL_RE.sub("", line).strip()
    line = line.strip(_QUOTES)
    line = _WHITESPACE_RE.sub(" ", line).strip()
    line = line.rstrip(" .,:;!?-–—")
    if not line:
        return ""
    lowered = line.lower()
    if lowered in _PLACEHOLDER_TITLES:
        return ""
    if "http://" in lowered or "https://" in lowered or "```" in line:
        return ""
    words = line.split(" ")
    if len(words) > MAX_TITLE_WORDS:
        line = " ".join(words[:MAX_TITLE_WORDS])
    if len(line) > MAX_TITLE_CHARS:
        line = line[:MAX_TITLE_CHARS].rsplit(" ", 1)[0] or line[:MAX_TITLE_CHARS]
    line = line.strip(_QUOTES)
    if not line:
        return ""
    return line[:1].upper() + line[1:]


def build_title_messages(prompt: str, reply: str = "") -> list[dict[str, str]]:
    """Builds the chat request that asks the model for a title."""
    user_parts = [f"First user message:\n{(prompt or '').strip()[:1500]}"]
    reply_text = (reply or "").strip()
    if reply_text:
        user_parts.append(f"First assistant reply:\n{reply_text[:1200]}")
    user_parts.append("Reply with the title only.")
    return [
        {"role": "system", "content": TITLE_SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]


def title_was_auto_generated(title: str, prompt: str) -> bool:
    """True when the current title is a placeholder or a copy of the first message."""
    clean = (title or "").strip()
    if clean.lower() in _PLACEHOLDER_TITLES:
        return True
    # A continued chat adds " (2)" to the old name.
    clean = re.sub(r"\s*\(\d+\)$", "", clean).strip()
    first_line = next(
        (line.strip() for line in (prompt or "").splitlines() if line.strip()),
        "",
    )
    if not first_line:
        return False
    return clean in {first_line[:45], first_line[:48], first_line[:60], first_line}
