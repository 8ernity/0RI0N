"use client";
import React, { useEffect, useState } from "react";
import type { MessageRecord } from "../../types/contracts";
import { ErrorBoundary } from "../common/ErrorBoundary";

const MIN_WIDTH_TO_SHOW = 760;
const MIN_MESSAGES = 2;
const SNIPPET_LENGTH = 150;

interface ConversationRailProps {
  messages: MessageRecord[];
  /** The scrolling element that holds the messages. */
  containerRef: React.RefObject<HTMLElement | null>;
}

/** Plain one-line preview of a message for the hover card. */
export function messageSnippet(message: Pick<MessageRecord, "role" | "content" | "attachments">, limit = SNIPPET_LENGTH): string {
  const raw = typeof message.content === "string" ? message.content : "";
  const text = raw
    .replace(/```[\s\S]*?```/g, " code ")
    .replace(/[`*_#>~|]/g, "")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  if (!text && message.attachments?.length) return `Image: ${message.attachments.map((a) => a.name).join(", ")}`;
  if (!text) return message.role === "user" ? "(empty message)" : "Worked on the task";
  return text.length > limit ? `${text.slice(0, limit).trimEnd()}…` : text;
}

function findMessageElement(container: HTMLElement | null, id: string): HTMLElement | null {
  if (!container) return null;
  for (const el of Array.from(container.querySelectorAll<HTMLElement>("[data-message-id]"))) {
    if (el.dataset.messageId === id) return el;
  }
  return null;
}

function RailInner({ messages, containerRef }: ConversationRailProps) {
  const items = messages.filter((m) => m.role === "user");
  // ORION's answer to each question: the first reply with text before your next message.
  const answers = new Map<string, string>();
  messages.forEach((m, i) => {
    if (m.role !== "user") return;
    for (let j = i + 1; j < messages.length && messages[j].role !== "user"; j++) {
      if (messages[j].role === "assistant" && typeof messages[j].content === "string" && messages[j].content.trim()) {
        answers.set(m.id, messageSnippet(messages[j], 240));
        break;
      }
    }
  });
  const [activeId, setActiveId] = useState<string | null>(null);
  const [hoverId, setHoverId] = useState<string | null>(null);
  const [wideEnough, setWideEnough] = useState(true);
  const itemKey = items.map((m) => m.id).join("|");

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const ids = itemKey ? itemKey.split("|") : [];
    let frame = 0;
    const measure = () => {
      frame = 0;
      setWideEnough(container.clientWidth >= MIN_WIDTH_TO_SHOW);
      const box = container.getBoundingClientRect();
      const atBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 8;
      const line = box.top + container.clientHeight * 0.3;
      let current: string | null = ids[0] ?? null;
      for (const id of ids) {
        const el = findMessageElement(container, id);
        if (el && el.getBoundingClientRect().top <= line) current = id;
      }
      if (atBottom && ids.length) current = ids[ids.length - 1];
      setActiveId(current);
    };
    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(measure);
    };
    container.addEventListener("scroll", schedule, { passive: true });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(schedule);
    observer?.observe(container);
    schedule();
    return () => {
      container.removeEventListener("scroll", schedule);
      observer?.disconnect();
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [containerRef, itemKey]);

  if (items.length < MIN_MESSAGES || !wideEnough) return null;

  const jump = (id: string) => {
    findMessageElement(containerRef.current, id)?.scrollIntoView({ behavior: "smooth", block: "start" });
    setActiveId(id);
  };
  const hoverIndex = hoverId ? items.findIndex((m) => m.id === hoverId) : -1;

  return (
    <nav
      aria-label="Your messages"
      className="absolute left-2 top-1/2 z-10 flex max-h-[70%] w-8 -translate-y-1/2 flex-col items-start"
      onMouseLeave={() => setHoverId(null)}
    >
      {items.map((m, index) => {
        const active = m.id === activeId;
        const distance = hoverIndex < 0 ? 99 : Math.abs(index - hoverIndex);
        // Every tick is the same size at rest. The hovered one grows and its neighbours lean toward it.
        const width = distance === 0 ? 26 : distance === 1 ? 17 : distance === 2 ? 13 : 10;
        const showCard = hoverId === m.id;
        return (
          <div key={m.id} className="relative flex shrink basis-[12px] items-center" style={{ minHeight: 4 }}>
            <button
              type="button"
              onClick={() => jump(m.id)}
              onMouseEnter={() => setHoverId(m.id)}
              onFocus={() => setHoverId(m.id)}
              onBlur={() => setHoverId(null)}
              aria-label={`Go to your message: ${messageSnippet(m)}`}
              aria-current={active ? "true" : undefined}
              className="flex h-full min-h-[4px] w-8 cursor-pointer items-center bg-transparent p-0"
            >
              <span
                className="block rounded-full transition-all duration-150"
                style={{
                  height: 2,
                  width,
                  backgroundColor: active || showCard ? "var(--orion-text)" : "var(--orion-text-secondary)",
                  opacity: active || showCard ? 1 : distance <= 2 ? 0.75 : 0.45,
                }}
              />
            </button>
            {showCard && (
              <div
                role="tooltip"
                className="pointer-events-none absolute left-11 top-1/2 z-30 w-[300px] -translate-y-1/2 rounded-xl border px-3.5 py-2.5 shadow-lg"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text)",
                }}
              >
                <div className="truncate text-[13px] font-semibold leading-snug">{messageSnippet(m)}</div>
                <div
                  className="mt-1 line-clamp-3 text-[13px] leading-snug"
                  style={{ color: "var(--orion-text-secondary)" }}
                >
                  {answers.get(m.id) ?? "No answer yet."}
                </div>
              </div>
            )}
          </div>
        );
      })}
    </nav>
  );
}
export function ConversationRail(props: ConversationRailProps) {
  return (
    <ErrorBoundary fallback={null}>
      <RailInner {...props} />
    </ErrorBoundary>
  );
}
