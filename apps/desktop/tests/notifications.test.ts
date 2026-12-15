import { describe, expect, it } from "vitest";
import type {
  NotificationPreferencesData,
  NotificationRecordItem,
} from "@web/types/settings";
import {
  formatDesktopNotification,
  isWithinQuietHours,
  selectNewVulnerabilityPopups,
  shouldDispatchDesktopPopup,
} from "../src/notifications";

function makePrefs(
  overrides: Partial<NotificationPreferencesData> = {}
): NotificationPreferencesData {
  return {
    channels: { in_app: true, desktop_native: true, email: false },
    events: {
      agent_task_completed: true,
      agent_failed: true,
      human_approval_required: true,
      ci_pipeline_failure: true,
      critical_vulnerability: true,
      security_scan_completed: true,
      repo_connection_lost: true,
      monitoring_failure: true,
      draft_pr_created: true,
    },
    min_severity: "info",
    frequency: "realtime",
    quiet_hours: { enabled: false, start: "22:00", end: "07:00" },
    repo_overrides: {},
    ...overrides,
  };
}

function makeItem(overrides: Partial<NotificationRecordItem> = {}): NotificationRecordItem {
  return {
    id: "notif-1",
    repo_id: "repo-1",
    event_type: "vulnerability_detected",
    severity: "high",
    title: "owner/repo: 2 vulnerability finding(s) detected",
    message: "Branch 'main' @ abc1234 — 2 finding(s).",
    is_read: false,
    created_at: "2026-12-08T15:55:00Z",
    ...overrides,
  };
}

describe("desktop vulnerability notification monitor", () => {
  it("dispatches popups for enriched vulnerability alerts and legacy non-zero scan alerts", () => {
    const prefs = makePrefs();
    expect(shouldDispatchDesktopPopup(makeItem(), prefs)).toBe(true);
    expect(
      shouldDispatchDesktopPopup(
        makeItem({
          event_type: "security_scan_completed",
          severity: "info",
          title: "Security scan completed",
          message: "Branch 'main' @ deadbee — 3 finding(s).",
        }),
        prefs
      )
    ).toBe(true);
    expect(
      shouldDispatchDesktopPopup(
        makeItem({
          event_type: "security_scan_completed",
          severity: "info",
          title: "Security scan completed",
          message: "Branch 'main' @ deadbee — 0 finding(s).",
        }),
        prefs
      )
    ).toBe(false);
    expect(
      shouldDispatchDesktopPopup(
        makeItem({ event_type: "agent_task_completed", severity: "info" }),
        prefs
      )
    ).toBe(false);
  });

  it("respects channel opt-out, repo mute, min_severity, and quiet hours", () => {
    const nowLate = new Date(2026, 11, 8, 23, 30, 0);
    expect(isWithinQuietHours({ enabled: true, start: "22:00", end: "07:00" }, nowLate)).toBe(true);

    expect(
      shouldDispatchDesktopPopup(
        makeItem(),
        makePrefs({ channels: { in_app: true, desktop_native: false, email: false } })
      )
    ).toBe(false);

    expect(
      shouldDispatchDesktopPopup(
        makeItem(),
        makePrefs({ repo_overrides: { "repo-1": { muted: true } } })
      )
    ).toBe(false);

    expect(
      shouldDispatchDesktopPopup(
        makeItem({ severity: "medium" }),
        makePrefs({ min_severity: "high" })
      )
    ).toBe(false);

    // Non-critical suppressed in quiet hours, critical still alerts
    const quietPrefs = makePrefs({
      quiet_hours: { enabled: true, start: "22:00", end: "07:00" },
    });
    expect(shouldDispatchDesktopPopup(makeItem({ severity: "high" }), quietPrefs, { now: nowLate })).toBe(false);
    expect(
      shouldDispatchDesktopPopup(
        makeItem({ event_type: "critical_vulnerability", severity: "critical" }),
        quietPrefs,
        { now: nowLate }
      )
    ).toBe(true);
  });

  it("suppresses stale notifications on initial seed but alerts on fresh or newly arriving ones", () => {
    const prefs = makePrefs();
    const now = new Date("2026-12-08T16:00:00Z");
    const stale = makeItem({ id: "old", created_at: "2026-12-08T15:00:00Z" });
    const fresh = makeItem({ id: "fresh", created_at: "2026-12-08T15:58:00Z" });

    const firstPass = selectNewVulnerabilityPopups([stale, fresh], new Set(), prefs, {
      isInitialSeed: true,
      now,
    });
    expect(firstPass.toNotify.map((n) => n.id)).toEqual(["fresh"]);
    expect(firstPass.nextSeenIds).toContain("old");
    expect(firstPass.nextSeenIds).toContain("fresh");

    const newer = makeItem({ id: "newer", created_at: "2026-12-08T16:00:10Z" });
    const secondPass = selectNewVulnerabilityPopups(
      [stale, fresh, newer],
      new Set(firstPass.nextSeenIds),
      prefs,
      { isInitialSeed: false, now: new Date("2026-12-08T16:00:15Z") }
    );
    expect(secondPass.toNotify.map((n) => n.id)).toEqual(["newer"]);
  });

  it("formats notification title cleanly for legacy scan alerts", () => {
    const formatted = formatDesktopNotification(
      makeItem({
        event_type: "security_scan_completed",
        severity: "info",
        title: "Security scan completed",
        message: "Branch 'main' @ 1234567 — 2 finding(s).",
      })
    );
    expect(formatted.title).toBe("ORION detected 2 vulnerability findings");
    expect(formatted.body).toContain("2 finding(s)");

    const chatAlert = formatDesktopNotification(
      makeItem({
        title: "ORION sent a message · 8ernity/CycloNet",
        message: "2 vulnerability finding(s) detected on main.",
      })
    );
    expect(chatAlert.title).toBe("ORION sent a message · 8ernity/CycloNet");
  });
});
