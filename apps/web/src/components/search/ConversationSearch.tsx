"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { CornerDownLeft, Loader2, MessageSquare, Search } from "lucide-react";
import { api } from "../../lib/api-client";
import { parseServerDate } from "../../lib/datetime";
import type { SessionSearchHit } from "../../types/contracts";

/** Opens the conversation search palette from anywhere. */
export const OPEN_SEARCH_EVENT = "orion:open-search";

const PANEL_STYLE = {
  backgroundColor: "var(--orion-surface)",
  borderColor: "var(--orion-border-strong)",
};

function relativeTime(value: string): string {
  const then = parseServerDate(value).getTime();
  if (!Number.isFinite(then)) return "";
  const diffMs = Date.now() - then;
  const minutes = Math.floor(diffMs / 60000);
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d`;
  return new Date(then).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function Highlight({ text, query }: { text: string; query: string }) {
  const trimmed = query.trim();
  if (!trimmed) return <>{text}</>;
  const needle = trimmed.toLowerCase();
  const parts: React.ReactNode[] = [];
  let cursor = 0;
  let index = text.toLowerCase().indexOf(needle);
  while (index >= 0) {
    if (index > cursor) parts.push(text.slice(cursor, index));
    parts.push(
      <mark
        key={`${index}-${parts.length}`}
        style={{ backgroundColor: "transparent", color: "var(--orion-text)", fontWeight: 600 }}
      >
        {text.slice(index, index + needle.length)}
      </mark>
    );
    cursor = index + needle.length;
    index = text.toLowerCase().indexOf(needle, cursor);
  }
  if (cursor < text.length) parts.push(text.slice(cursor));
  return <>{parts}</>;
}

export function ConversationSearch() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SessionSearchHit[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  const close = useCallback(() => {
    setOpen(false);
    setQuery("");
    setHits([]);
    setError(null);
    setActiveIndex(0);
  }, []);

  const openPalette = useCallback(() => {
    setOpen(true);
    window.setTimeout(() => inputRef.current?.focus(), 20);
  }, []);

  // Global open triggers: the sidebar search button, Ctrl/Cmd+K, and the legacy event.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen((value) => {
          if (!value) return value;
          setQuery("");
          setHits([]);
          setError(null);
          return false;
        });
      }
    };
    const onOpenEvent = () => openPalette();
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener(OPEN_SEARCH_EVENT, onOpenEvent);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener(OPEN_SEARCH_EVENT, onOpenEvent);
    };
  }, [openPalette]);

  const onQueryChange = useCallback((value: string) => {
    setQuery(value);
    setActiveIndex(0);
    if (value.trim().length < 2) {
      setHits([]);
      setError(null);
      setLoading(false);
      return;
    }
    setLoading(true);
  }, []);

  // Query the backend across all conversations, debounced.
  useEffect(() => {
    if (!open) return;
    const trimmed = query.trim();
    if (trimmed.length < 2) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const results = await api.searchSessions(trimmed, 20);
        if (cancelled) return;
        setHits(results);
        setActiveIndex(0);
        setError(null);
      } catch (err) {
        if (cancelled) return;
        setHits([]);
        setError(err instanceof Error ? err.message : "Search failed. Try again.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, query]);

  const openHit = useCallback(
    (hit: SessionSearchHit) => {
      window.dispatchEvent(new CustomEvent("orion:session-selected", { detail: { sessionId: hit.session_id } }));
      router.push(`/?session=${hit.session_id}`);
      close();
    },
    [close, router]
  );

  const onInputKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((index) => (hits.length ? (index + 1) % hits.length : 0));
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((index) => (hits.length ? (index - 1 + hits.length) % hits.length : 0));
      return;
    }
    if (event.key === "Enter" && hits[activeIndex]) {
      event.preventDefault();
      openHit(hits[activeIndex]);
    }
  };

  useEffect(() => {
    if (!open) return;
    const row = listRef.current?.querySelector<HTMLElement>(`[data-hit-index="${activeIndex}"]`);
    row?.scrollIntoView({ block: "nearest" });
  }, [activeIndex, open]);

  const hint = useMemo(() => {
    const trimmed = query.trim();
    if (trimmed.length === 0) return "Type to search every conversation";
    if (trimmed.length < 2) return "Type one more character";
    return "";
  }, [query]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[90] flex items-start justify-center px-4 pt-[12vh]"
      style={{ backgroundColor: "rgba(0, 0, 0, 0.55)", backdropFilter: "blur(2px)" }}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close();
      }}
      role="dialog"
      aria-modal="true"
      aria-label="Search conversations"
    >
      <div
        className="w-full max-w-[680px] overflow-hidden rounded-xl border shadow-2xl"
        style={PANEL_STYLE}
      >
        <div className="flex items-center gap-2.5 border-b px-4 py-3" style={{ borderColor: "var(--orion-border)" }}>
          <Search className="h-4 w-4 shrink-0" style={{ color: "var(--orion-text-secondary)" }} />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            onKeyDown={onInputKeyDown}
            placeholder="Search conversations"
            autoFocus
            spellCheck={false}
            className="h-6 w-full bg-transparent text-[15px] outline-none placeholder:text-[var(--orion-text-secondary)]"
            style={{ color: "var(--orion-text)" }}
            aria-label="Search conversations"
          />
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" style={{ color: "var(--orion-text-secondary)" }} />
          ) : (
            <kbd
              className="rounded border px-1.5 py-0.5 text-[10.5px]"
              style={{ borderColor: "var(--orion-border-strong)", color: "var(--orion-text-secondary)" }}
            >
              Esc
            </kbd>
          )}
        </div>

        <div className="max-h-[52vh] overflow-y-auto" ref={listRef}>
          {hits.length > 0 && (
            <div
              className="px-4 pt-3 pb-1 text-[11.5px] font-medium uppercase tracking-wide"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              Chats
            </div>
          )}
          {hits.map((hit, index) => {
            const active = index === activeIndex;
            return (
              <button
                key={hit.session_id}
                type="button"
                data-hit-index={index}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => openHit(hit)}
                className="flex w-full items-start gap-3 px-4 py-2.5 text-left transition"
                style={{
                  backgroundColor: active ? "var(--orion-surface-hover)" : "transparent",
                  borderLeft: active ? "2px solid var(--orion-accent)" : "2px solid transparent",
                }}
              >
                <MessageSquare
                  className="mt-0.5 h-4 w-4 shrink-0"
                  style={{ color: "var(--orion-text-secondary)" }}
                  strokeWidth={1.7}
                />
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline justify-between gap-3">
                    <span className="truncate text-[14px] font-medium" style={{ color: "var(--orion-text)" }}>
                      <Highlight text={hit.title} query={hit.match === "title" ? query : ""} />
                    </span>
                    <span className="shrink-0 text-[11.5px]" style={{ color: "var(--orion-text-subtle)" }}>
                      {hit.repo_full_name || "General"} · {relativeTime(hit.updated_at)}
                    </span>
                  </span>
                  <span
                    className="mt-0.5 block truncate text-[12.5px]"
                    style={{ color: "var(--orion-text-secondary)" }}
                  >
                    <Highlight text={hit.snippet || hit.title} query={query} />
                  </span>
                </span>
              </button>
            );
          })}

          {hint && hits.length === 0 && !loading && (
            <div className="px-4 py-8 text-center text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
              {hint}
            </div>
          )}
          {!hint && !loading && !error && hits.length === 0 && (
            <div className="px-4 py-8 text-center text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
              No conversations match “{query.trim()}”
            </div>
          )}
          {error && (
            <div className="px-4 py-8 text-center text-[13px]" style={{ color: "#D96B6B" }}>
              {error}
            </div>
          )}
        </div>

        <div
          className="flex items-center justify-between border-t px-4 py-2 text-[11.5px]"
          style={{ borderColor: "var(--orion-border)", color: "var(--orion-text-subtle)" }}
        >
          <span className="flex items-center gap-3">
            <span>↑↓ to move</span>
            <span className="flex items-center gap-1">
              <CornerDownLeft className="h-3 w-3" /> to open
            </span>
          </span>
          <span>{hits.length > 0 ? `${hits.length} chat${hits.length === 1 ? "" : "s"}` : "Esc to close"}</span>
        </div>
      </div>
    </div>
  );
}
