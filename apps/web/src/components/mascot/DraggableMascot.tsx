"use client";

import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

const POSITION_KEY = "orion_mascot_position";
const HIDDEN_KEY = "orion_mascot_hidden";
const VISIBILITY_EVENT = "orion:mascot-visibility-change";
const MASCOT_SIZE = 92;
const MARGIN = 12;
const DRAG_THRESHOLD_PX = 5;
const COMPOSER_TUCK_PX = 16;
const SIDEBAR_TUCK_PX = 16;
const HEADER_TUCK_PX = 16;

// Sprite sheet cells (matching page-mascot 3x3 layout)
const DIRECTIONS = [
  "up-left",
  "up",
  "up-right",
  "left",
  "center",
  "right",
  "down-left",
  "down",
  "down-right",
] as const;

const REACTIONS = [
  "blink",
  "heart",
  "sparkle",
  "surprised",
  "wink",
  "bashful",
  "sleepy",
  "dizzy",
  "delighted",
] as const;

// Clockwise from right, matching atan2 with y pointing down.
const CLOCKWISE: readonly (typeof DIRECTIONS)[number][] = [
  "right",
  "down-right",
  "down",
  "down-left",
  "left",
  "up-left",
  "up",
  "up-right",
];

const SECTOR = (Math.PI * 2) / CLOCKWISE.length;
const HYSTERESIS = 0.12;
const DEAD_ZONE = 64;
const PAYOFFS: readonly (typeof REACTIONS)[number][] = ["heart", "sparkle", "delighted"];
const BOOP_PAYOFF_MS = 120;
const BOOP_END_MS = 560;
const SQUASH_MS = 420;
const DIZZY_AFTER = 4;
const DIZZY_WINDOW_MS = 1600;
const DIZZY_END_MS = 1100;

const SQUASH_KEYFRAMES: Keyframe[] = [
  { transform: "scale(1, 1)", easing: "ease-in" },
  { transform: "scale(1.10, 0.86)", offset: 0.18, easing: "ease-out" },
  { transform: "scale(0.95, 1.08)", offset: 0.45, easing: "ease-in-out" },
  { transform: "scale(1.03, 0.97)", offset: 0.72, easing: "ease-in-out" },
  { transform: "scale(1, 1)" },
];

type DirectionName = (typeof DIRECTIONS)[number];
type ReactionName = (typeof REACTIONS)[number];
type DockMode = "composer" | "sidebar" | "header";

type DockState = {
  mode: DockMode;
  x: number;
  y: number;
  /** Relative offset along the active rail (0..1). */
  ratio: number;
};

type Point = { x: number; y: number };

function cellPosition(index: number): string {
  return `${(index % 3) * 50}% ${Math.floor(index / 3) * 50}%`;
}

function wrapAngle(angle: number): number {
  return Math.atan2(Math.sin(angle), Math.cos(angle));
}

function subscribeMascotVisibility(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onStorage = (e: StorageEvent) => {
    if (e.key === HIDDEN_KEY) callback();
  };
  window.addEventListener(VISIBILITY_EVENT, callback);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(VISIBILITY_EVENT, callback);
    window.removeEventListener("storage", onStorage);
  };
}

function getMascotVisibleSnapshot(): boolean {
  try {
    return localStorage.getItem(HIDDEN_KEY) !== "1";
  } catch {
    return true;
  }
}

export function setMascotVisible(visible: boolean): void {
  try {
    if (visible) {
      localStorage.removeItem(HIDDEN_KEY);
    } else {
      localStorage.setItem(HIDDEN_KEY, "1");
    }
  } catch {
    // Ignore storage errors
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(VISIBILITY_EVENT));
  }
}

export function useMascotVisible(): boolean {
  return useSyncExternalStore(
    subscribeMascotVisibility,
    getMascotVisibleSnapshot,
    () => true
  );
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(min, value), max);
}

function clampToViewport(point: Point, size: number): Point {
  if (typeof window === "undefined") return point;
  const maxX = Math.max(MARGIN, window.innerWidth - size - MARGIN);
  const maxY = Math.max(MARGIN, window.innerHeight - size - MARGIN);
  return {
    x: clamp(point.x, MARGIN, maxX),
    y: clamp(point.y, MARGIN, maxY),
  };
}

function getComposerRect(): DOMRect | null {
  if (typeof document === "undefined") return null;
  const el = document.querySelector<HTMLElement>(
    "[data-orion-composer], .rounded-\\[26px\\]"
  );
  if (!el) return null;
  const rect = el.getBoundingClientRect();
  return rect.width > 120 && rect.height > 40 ? rect : null;
}

function getSidebarRect(): DOMRect | null {
  if (typeof document === "undefined") return null;
  const asides = Array.from(document.querySelectorAll<HTMLElement>("aside"));
  let best: DOMRect | null = null;
  for (const el of asides) {
    const rect = el.getBoundingClientRect();
    if (rect.width <= 30 || rect.height <= 120) continue;
    if (!best || rect.right > best.right) {
      best = rect;
    }
  }
  return best;
}

function getHeaderRect(): DOMRect | null {
  if (typeof document === "undefined") return null;
  const headers = Array.from(document.querySelectorAll<HTMLElement>("header"));
  let best: DOMRect | null = null;
  for (const el of headers) {
    if (el.closest("aside")) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 180 || rect.height <= 24) continue;
    if (!best || rect.width > best.width) {
      best = rect;
    }
  }
  return best;
}

function computeComposerDock(rect: DOMRect, ratio: number, size: number): Point {
  const minX = rect.left + 8;
  const maxX = Math.max(minX, rect.right - size - 8);
  const x = minX + (maxX - minX) * clamp(ratio, 0, 1);
  const y = rect.top - size + COMPOSER_TUCK_PX;
  return clampToViewport({ x, y }, size);
}

function computeSidebarDock(rect: DOMRect, ratio: number, size: number): Point {
  const minY = Math.max(MARGIN, rect.top + 48);
  const maxY = Math.max(minY, rect.bottom - size - 24);
  const x = rect.right - SIDEBAR_TUCK_PX;
  const y = minY + (maxY - minY) * clamp(ratio, 0, 1);
  return clampToViewport({ x, y }, size);
}

function computeHeaderDock(rect: DOMRect, ratio: number, size: number): Point {
  const minX = Math.max(MARGIN, rect.left + 8);
  const maxX = Math.max(minX, rect.right - size - 8);
  const x = minX + (maxX - minX) * clamp(ratio, 0, 1);
  const y = rect.bottom - HEADER_TUCK_PX;
  return clampToViewport({ x, y }, size);
}

function resolveDockPosition(dock: DockState, size: number): DockState {
  if (dock.mode === "composer") {
    const rect = getComposerRect();
    if (rect) {
      const p = computeComposerDock(rect, dock.ratio, size);
      return { ...dock, x: p.x, y: p.y };
    }
  } else if (dock.mode === "sidebar") {
    const rect = getSidebarRect();
    if (rect) {
      const p = computeSidebarDock(rect, dock.ratio, size);
      return { ...dock, x: p.x, y: p.y };
    }
  } else if (dock.mode === "header") {
    const rect = getHeaderRect();
    if (rect) {
      const p = computeHeaderDock(rect, dock.ratio, size);
      return { ...dock, x: p.x, y: p.y };
    }
  }
  const p = clampToViewport({ x: dock.x, y: dock.y }, size);
  return { ...dock, x: p.x, y: p.y };
}

function getDefaultDock(size: number): DockState {
  if (typeof window === "undefined") {
    return { mode: "composer", x: 24, y: 24, ratio: 0.96 };
  }
  const rect = getComposerRect();
  if (rect) {
    const p = computeComposerDock(rect, 0.96, size);
    return { mode: "composer", x: p.x, y: p.y, ratio: 0.96 };
  }
  const fallback = clampToViewport(
    {
      x: window.innerWidth - size - 180,
      y: window.innerHeight - size - 132,
    },
    size
  );
  return { mode: "composer", x: fallback.x, y: fallback.y, ratio: 0.96 };
}

function snapToNearestSurface(candidate: Point, size: number): DockState {
  const options: { dock: DockState; dist: number }[] = [];

  const composerRect = getComposerRect();
  if (composerRect) {
    const minX = composerRect.left + 8;
    const maxX = Math.max(minX, composerRect.right - size - 8);
    const ratio = maxX > minX ? clamp((candidate.x - minX) / (maxX - minX), 0, 1) : 0.96;
    const p = computeComposerDock(composerRect, ratio, size);
    options.push({
      dock: { mode: "composer", x: p.x, y: p.y, ratio },
      dist: Math.hypot(candidate.x - p.x, candidate.y - p.y),
    });
  }

  const sidebarRect = getSidebarRect();
  if (sidebarRect) {
    const minY = Math.max(MARGIN, sidebarRect.top + 48);
    const maxY = Math.max(minY, sidebarRect.bottom - size - 24);
    const ratio = maxY > minY ? clamp((candidate.y - minY) / (maxY - minY), 0, 1) : 0.4;
    const p = computeSidebarDock(sidebarRect, ratio, size);
    options.push({
      dock: { mode: "sidebar", x: p.x, y: p.y, ratio },
      dist: Math.hypot(candidate.x - p.x, candidate.y - p.y),
    });
  }

  const headerRect = getHeaderRect();
  if (headerRect) {
    const minX = Math.max(MARGIN, headerRect.left + 8);
    const maxX = Math.max(minX, headerRect.right - size - 8);
    const ratio = maxX > minX ? clamp((candidate.x - minX) / (maxX - minX), 0, 1) : 0.5;
    const p = computeHeaderDock(headerRect, ratio, size);
    options.push({
      dock: { mode: "header", x: p.x, y: p.y, ratio },
      dist: Math.hypot(candidate.x - p.x, candidate.y - p.y),
    });
  }

  if (options.length === 0) return getDefaultDock(size);
  options.sort((a, b) => a.dist - b.dist);
  return options[0].dock;
}

function loadSavedDock(size: number): DockState {
  if (typeof window === "undefined") {
    return { mode: "composer", x: 24, y: 24, ratio: 0.96 };
  }
  try {
    const raw = localStorage.getItem(POSITION_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<DockState>;
      if (
        parsed.mode === "composer" ||
        parsed.mode === "sidebar" ||
        parsed.mode === "header"
      ) {
        const ratio = typeof parsed.ratio === "number" ? clamp(parsed.ratio, 0, 1) : 0.96;
        return resolveDockPosition(
          { mode: parsed.mode, x: parsed.x ?? 24, y: parsed.y ?? 24, ratio },
          size
        );
      }
      if (typeof parsed.x === "number" && typeof parsed.y === "number") {
        return snapToNearestSurface({ x: parsed.x, y: parsed.y }, size);
      }
    }
  } catch {
    // Ignore invalid storage values
  }
  return getDefaultDock(size);
}

export function DraggableMascot({
  size = MASCOT_SIZE,
  directions = "/mascots/skater-directions.webp",
  reactions = "/mascots/skater-reactions.webp",
}: {
  size?: number;
  directions?: string;
  reactions?: string;
}) {
  const mounted = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false
  );
  const visible = useMascotVisible();
  const [dock, setDock] = useState<DockState>(() => loadSavedDock(size));
  const [dragPos, setDragPos] = useState<Point | null>(null);
  const [menuPos, setMenuPos] = useState<Point | null>(null);
  const [direction, setDirection] = useState<DirectionName>("center");
  const [reaction, setReaction] = useState<ReactionName | null>(null);

  const dragging = dragPos !== null;
  const rotationDeg = dragging
    ? 0
    : dock.mode === "sidebar"
      ? 90
      : dock.mode === "header"
        ? 180
        : 0;

  const rootRef = useRef<HTMLDivElement | null>(null);
  const squashRef = useRef<HTMLSpanElement | null>(null);
  const rotationRef = useRef(rotationDeg);
  const timersRef = useRef<number[]>([]);
  const boopsRef = useRef({ count: 0, at: 0 });
  const dragStateRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
    moved: boolean;
  } | null>(null);
  const suppressClickRef = useRef(false);

  useEffect(() => {
    rotationRef.current = rotationDeg;
  }, [rotationDeg]);

  // Rotation-aware cursor tracking so eyes always look at the real pointer at 0°, 90°, and 180°.
  useEffect(() => {
    if (!mounted || !visible) return;
    if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;

    let sector = -1;
    let pointer: Point | null = null;

    const aim = () => {
      const el = rootRef.current;
      if (!el || !pointer) return;
      const box = el.getBoundingClientRect();
      const dx = pointer.x - (box.left + box.width / 2);
      const dy = pointer.y - (box.top + box.height / 2);
      if (Math.hypot(dx, dy) < DEAD_ZONE) {
        sector = -1;
        setDirection("center");
        return;
      }
      // Convert screen pointer angle into the mascot's own rotated local frame.
      const screenAngle = Math.atan2(dy, dx);
      const localAngle = wrapAngle(screenAngle - (rotationRef.current * Math.PI) / 180);
      if (sector !== -1 && Math.abs(wrapAngle(localAngle - sector * SECTOR)) < SECTOR / 2 + HYSTERESIS) {
        return;
      }
      sector = (Math.round(localAngle / SECTOR) + CLOCKWISE.length) % CLOCKWISE.length;
      setDirection(CLOCKWISE[sector]);
    };

    const onPointerMove = (e: PointerEvent) => {
      pointer = { x: e.clientX, y: e.clientY };
      aim();
    };

    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("scroll", aim, { passive: true });
    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("scroll", aim);
    };
  }, [mounted, visible, rotationDeg]);

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      timers.forEach(window.clearTimeout);
    };
  }, []);

  // Keep docked mascot stuck to its surface across resizes/layout changes.
  useEffect(() => {
    if (!mounted) return;
    let rafId = 0;
    const syncPosition = () => {
      if (dragStateRef.current?.moved) return;
      cancelAnimationFrame(rafId);
      rafId = window.requestAnimationFrame(() => {
        setDock((prev) => {
          const next = resolveDockPosition(prev, size);
          if (Math.abs(next.x - prev.x) < 0.5 && Math.abs(next.y - prev.y) < 0.5) {
            return prev;
          }
          return next;
        });
      });
    };

    syncPosition();
    window.addEventListener("resize", syncPosition);
    window.addEventListener("orion:toggle-sidebar", syncPosition);

    const observer = new MutationObserver(syncPosition);
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["style", "class"],
    });

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", syncPosition);
      window.removeEventListener("orion:toggle-sidebar", syncPosition);
      observer.disconnect();
    };
  }, [mounted, size]);

  // Close the right-click menu on outside click or Escape.
  useEffect(() => {
    if (!menuPos) return;
    const close = () => setMenuPos(null);
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [menuPos]);

  const boop = useCallback(() => {
    timersRef.current.forEach(window.clearTimeout);
    timersRef.current = [];
    const later = (ms: number, next: ReactionName | null) => {
      timersRef.current.push(window.setTimeout(() => setReaction(next), ms));
    };

    const now = Date.now();
    const boops = boopsRef.current;
    boops.count = now - boops.at < DIZZY_WINDOW_MS ? boops.count + 1 : 1;
    boops.at = now;

    if (boops.count >= DIZZY_AFTER) {
      boops.count = 0;
      setReaction("dizzy");
      later(DIZZY_END_MS, null);
    } else {
      setReaction("blink");
      later(BOOP_PAYOFF_MS, PAYOFFS[(boops.count - 1) % PAYOFFS.length]);
      later(BOOP_END_MS, null);
    }

    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    squashRef.current?.animate(SQUASH_KEYFRAMES, { duration: SQUASH_MS, easing: "linear" });
  }, []);

  const handlePointerDown = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      if (e.button !== 0 && e.pointerType === "mouse") return;
      setMenuPos(null);
      e.currentTarget.setPointerCapture(e.pointerId);
      dragStateRef.current = {
        pointerId: e.pointerId,
        startX: e.clientX,
        startY: e.clientY,
        originX: dock.x,
        originY: dock.y,
        moved: false,
      };
    },
    [dock.x, dock.y]
  );

  const handlePointerMove = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const state = dragStateRef.current;
      if (!state || state.pointerId !== e.pointerId) return;

      const dx = e.clientX - state.startX;
      const dy = e.clientY - state.startY;
      if (!state.moved && Math.hypot(dx, dy) > DRAG_THRESHOLD_PX) {
        state.moved = true;
      }

      if (state.moved) {
        setDragPos(clampToViewport({ x: state.originX + dx, y: state.originY + dy }, size));
      }
    },
    [size]
  );

  const finishDrag = useCallback(
    (e: React.PointerEvent<HTMLDivElement>) => {
      const state = dragStateRef.current;
      if (!state || state.pointerId !== e.pointerId) return;

      if (e.currentTarget.hasPointerCapture(e.pointerId)) {
        e.currentTarget.releasePointerCapture(e.pointerId);
      }

      const moved = state.moved;
      const dropPoint = clampToViewport(
        { x: state.originX + (e.clientX - state.startX), y: state.originY + (e.clientY - state.startY) },
        size
      );
      dragStateRef.current = null;
      setDragPos(null);

      if (moved) {
        suppressClickRef.current = true;
        const snapped = snapToNearestSurface(dropPoint, size);
        setDock(snapped);
        try {
          localStorage.setItem(POSITION_KEY, JSON.stringify(snapped));
        } catch {
          // Ignore storage quota errors
        }
      }
    },
    [size]
  );

  const handleClickCapture = useCallback((e: React.MouseEvent<HTMLDivElement>) => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false;
      e.preventDefault();
      e.stopPropagation();
    }
  }, []);

  const handleContextMenu = useCallback((e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    const menuWidth = 156;
    const menuHeight = 84;
    const x = clamp(e.clientX, MARGIN, window.innerWidth - menuWidth - MARGIN);
    const y = clamp(e.clientY, MARGIN, window.innerHeight - menuHeight - MARGIN);
    setMenuPos({ x, y });
  }, []);

  const handleHide = useCallback(() => {
    setMenuPos(null);
    setMascotVisible(false);
  }, []);

  const handleResetPosition = useCallback(() => {
    setMenuPos(null);
    try {
      localStorage.removeItem(POSITION_KEY);
    } catch {
      // Ignore storage errors
    }
    setDock(getDefaultDock(size));
  }, [size]);

  if (!mounted || !visible) return null;

  const renderX = dragPos ? dragPos.x : dock.x;
  const renderY = dragPos ? dragPos.y : dock.y;

  return (
    <>
      <div
        ref={rootRef}
        className="fixed z-50 select-none"
        style={{
          left: `${renderX}px`,
          top: `${renderY}px`,
          width: `${size}px`,
          height: `${size}px`,
          touchAction: "none",
          cursor: dragging ? "grabbing" : "grab",
          transform: `rotate(${rotationDeg}deg)`,
          transformOrigin: "center center",
          filter: dragging
            ? "drop-shadow(0 12px 24px rgba(0, 0, 0, 0.55))"
            : "drop-shadow(0 6px 14px rgba(0, 0, 0, 0.4))",
          transition: dragging
            ? "none"
            : "left 260ms cubic-bezier(0.22, 1, 0.36, 1), top 260ms cubic-bezier(0.22, 1, 0.36, 1), transform 260ms cubic-bezier(0.22, 1, 0.36, 1), filter 160ms ease",
        }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={finishDrag}
        onPointerCancel={finishDrag}
        onClickCapture={handleClickCapture}
        onContextMenu={handleContextMenu}
        aria-label="ORION skater mascot (drag anywhere and release to stick to chat box, sidebar, or header)"
        title="Drag anywhere • Release to stick • Click for reaction • Right-click for options"
      >
        <button
          type="button"
          onClick={boop}
          aria-label="Boop the ORION skater mascot"
          style={{
            position: "relative",
            display: "block",
            width: size,
            height: size,
            padding: 0,
            border: 0,
            background: "transparent",
            appearance: "none",
            cursor: dragging ? "grabbing" : "pointer",
            userSelect: "none",
            pointerEvents: dragging ? "none" : "auto",
          }}
        >
          <span
            ref={squashRef}
            style={{
              position: "relative",
              display: "block",
              width: "100%",
              height: "100%",
              transformOrigin: "50% 78%",
            }}
          >
            <span
              style={{
                position: "absolute",
                inset: 0,
                backgroundSize: "300% 300%",
                backgroundRepeat: "no-repeat",
                backgroundPosition: cellPosition(DIRECTIONS.indexOf(direction)),
                backgroundImage: `url(${directions})`,
                opacity: reaction ? 0 : 1,
              }}
            />
            <span
              style={{
                position: "absolute",
                inset: 0,
                backgroundSize: "300% 300%",
                backgroundRepeat: "no-repeat",
                backgroundPosition: cellPosition(REACTIONS.indexOf(reaction ?? "blink")),
                backgroundImage: `url(${reactions})`,
                opacity: reaction ? 1 : 0,
              }}
            />
          </span>
        </button>
      </div>

      {menuPos && (
        <div
          role="menu"
          className="fixed z-[60] min-w-[152px] overflow-hidden rounded-xl border py-1 text-[13px] shadow-2xl"
          style={{
            left: `${menuPos.x}px`,
            top: `${menuPos.y}px`,
            backgroundColor: "var(--orion-surface, #1C1C1E)",
            borderColor: "var(--orion-border, rgba(255,255,255,0.12))",
            color: "var(--orion-text, #EDEDED)",
          }}
          onPointerDown={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            role="menuitem"
            onClick={handleHide}
            className="flex w-full items-center px-3 py-2 text-left hover:bg-[var(--orion-surface-hover)] cursor-pointer"
          >
            Hide Mascot
          </button>
          <button
            type="button"
            role="menuitem"
            onClick={handleResetPosition}
            className="flex w-full items-center px-3 py-2 text-left hover:bg-[var(--orion-surface-hover)] cursor-pointer"
            style={{ color: "var(--orion-text-secondary, #A1A1AA)" }}
          >
            Reset Position
          </button>
        </div>
      )}
    </>
  );
}
