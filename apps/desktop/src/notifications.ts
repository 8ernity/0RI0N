import type {
  NotificationPreferencesData,
  NotificationRecordItem,
} from "@web/types/settings";

export const SEEN_NOTIFICATIONS_STORAGE_KEY = "orion_desktop_notified_ids_v1";
export const DESKTOP_OPT_OUT_STORAGE_KEY = "orion_desktop_native_opt_out";
export const INITIAL_SEED_WINDOW_MS = 10 * 60 * 1000;
const MAX_STORED_SEEN_IDS = 300;

const SEVERITY_RANK: Record<string, number> = {
  info: 0,
  warning: 1,
  low: 1,
  medium: 2,
  high: 3,
  critical: 4,
};

function parseMinutes(hhmm: string): number | null {
  const match = /^(\d{1,2}):(\d{2})$/.exec((hhmm || "").trim());
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59) return null;
  return hours * 60 + minutes;
}

export function isWithinQuietHours(
  quietHours: NotificationPreferencesData["quiet_hours"] | undefined,
  now: Date = new Date()
): boolean {
  if (!quietHours?.enabled) return false;
  const start = parseMinutes(quietHours.start);
  const end = parseMinutes(quietHours.end);
  if (start === null || end === null || start === end) return false;

  const current = now.getHours() * 60 + now.getMinutes();
  if (start < end) {
    return current >= start && current < end;
  }
  return current >= start || current < end;
}

export function extractFindingsCount(item: NotificationRecordItem): number {
  const match = /(\d+)\s+finding\(s\)/i.exec(item.message || "");
  if (match) return Number(match[1]);
  const titleMatch = /\((\d+)\)/.exec(item.title || "");
  if (item.event_type === "critical_vulnerability" && titleMatch) {
    return Number(titleMatch[1]);
  }
  return 0;
}

export function isVulnerabilityNotification(item: NotificationRecordItem): boolean {
  if (
    item.event_type === "critical_vulnerability" ||
    item.event_type === "vulnerability_detected"
  ) {
    return true;
  }
  if (item.event_type === "security_scan_completed") {
    return extractFindingsCount(item) > 0;
  }
  return false;
}

export function effectiveNotificationSeverity(item: NotificationRecordItem): string {
  const raw = (item.severity || "info").toLowerCase();
  if (raw !== "info") return raw;
  // On older backends (e.g. 550583d), non-critical scans with findings arrive as "info".
  if (isVulnerabilityNotification(item)) {
    return "warning";
  }
  return "info";
}

export function shouldDispatchDesktopPopup(
  item: NotificationRecordItem,
  prefs: NotificationPreferencesData | null,
  options: {
    now?: Date;
    optedOut?: boolean;
  } = {}
): boolean {
  if (item.is_read) return false;
  if (options.optedOut) return false;
  if (prefs && prefs.channels?.desktop_native === false) return false;
  if (!isVulnerabilityNotification(item)) return false;

  if (item.repo_id && prefs?.repo_overrides?.[item.repo_id]?.muted) {
    return false;
  }

  const effSeverity = effectiveNotificationSeverity(item);
  const minSeverity = (prefs?.min_severity || "info").toLowerCase();
  if ((SEVERITY_RANK[effSeverity] ?? 0) < (SEVERITY_RANK[minSeverity] ?? 0)) {
    return false;
  }

  if (effSeverity !== "critical" && isWithinQuietHours(prefs?.quiet_hours, options.now)) {
    return false;
  }

  return true;
}

export function formatDesktopNotification(item: NotificationRecordItem): {
  title: string;
  body: string;
} {
  const count = extractFindingsCount(item);
  const isCritical = effectiveNotificationSeverity(item) === "critical";
  const defaultTitle = isCritical
    ? "ORION Critical Vulnerability Detected"
    : count > 0
      ? `ORION detected ${count} vulnerability finding${count === 1 ? "" : "s"}`
      : "ORION Vulnerability Detected";
  const rawTitle = (item.title || "").trim();
  const title =
    rawTitle && rawTitle !== "Security scan completed"
      ? /^orion\b/i.test(rawTitle)
        ? rawTitle
        : `ORION · ${rawTitle}`
      : defaultTitle;
  return {
    title,
    body: item.message || "Open Security Command Center to review findings and remediate.",
  };
}

export function selectNewVulnerabilityPopups(
  items: NotificationRecordItem[],
  seenIds: Set<string>,
  prefs: NotificationPreferencesData | null,
  options: {
    isInitialSeed?: boolean;
    now?: Date;
    optedOut?: boolean;
  } = {}
): { toNotify: NotificationRecordItem[]; nextSeenIds: string[] } {
  const now = options.now ?? new Date();
  const nextSeen = new Set(seenIds);
  const toNotify: NotificationRecordItem[] = [];

  for (const item of items) {
    const alreadySeen = nextSeen.has(item.id);
    nextSeen.add(item.id);
    if (alreadySeen) continue;

    if (!shouldDispatchDesktopPopup(item, prefs, { now, optedOut: options.optedOut })) {
      continue;
    }

    if (options.isInitialSeed) {
      const createdAtMs = Date.parse(
        item.created_at.endsWith("Z") ? item.created_at : `${item.created_at}Z`
      );
      if (Number.isNaN(createdAtMs) || now.getTime() - createdAtMs > INITIAL_SEED_WINDOW_MS) {
        continue;
      }
    }

    toNotify.push(item);
  }

  const ordered = Array.from(nextSeen);
  const nextSeenIds =
    ordered.length > MAX_STORED_SEEN_IDS
      ? ordered.slice(ordered.length - MAX_STORED_SEEN_IDS)
      : ordered;

  return { toNotify, nextSeenIds };
}

export function loadSeenNotificationIds(): { ids: Set<string>; hasSeed: boolean } {
  try {
    const raw = window.localStorage.getItem(SEEN_NOTIFICATIONS_STORAGE_KEY);
    if (!raw) return { ids: new Set(), hasSeed: false };
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return { ids: new Set(), hasSeed: false };
    return {
      ids: new Set(parsed.filter((v): v is string => typeof v === "string")),
      hasSeed: true,
    };
  } catch {
    return { ids: new Set(), hasSeed: false };
  }
}

export function saveSeenNotificationIds(ids: string[]): void {
  try {
    window.localStorage.setItem(SEEN_NOTIFICATIONS_STORAGE_KEY, JSON.stringify(ids));
  } catch {
    // Ignore storage errors
  }
}
