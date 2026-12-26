import { useState, useEffect, useRef, Suspense } from "react";
import { parseDesktopRoute, DesktopRoute } from "./router";
import { api } from "@web/lib/api-client";
import type { NotificationPreferencesData } from "@web/types/settings";
import {
  DESKTOP_OPT_OUT_STORAGE_KEY,
  formatDesktopNotification,
  loadSeenNotificationIds,
  saveSeenNotificationIds,
  selectNewVulnerabilityPopups,
} from "./notifications";
import { DesktopHeader } from "./components/DesktopHeader";
import { BackendConnectionModal } from "./components/BackendConnectionModal";
import { AuthProvider, useAuth } from "@web/components/auth/AuthProvider";
import { AuthGate } from "@web/components/auth/AuthGate";
import { ThemeProvider } from "@web/components/theme/ThemeProvider";
import { DraggableMascot } from "@web/components/mascot/DraggableMascot";
import OrionHomePage from "@web/app/page";
import RepositoriesPage from "@web/app/repositories/page";
import SecurityPage from "@web/app/security/page";
import CIMonitorPage from "@web/app/ci-monitor/page";
import PullRequestsPage from "@web/app/pull-requests/page";
import IntegrationsPage from "@web/app/integrations/page";
import MissionControlPage from "@web/app/mission-control/page";
import ControlPlanePage from "@web/app/control-plane/page";
import SettingsRoutePage from "@web/app/settings/page";
import BillingRoutePage from "@web/app/billing/page";

async function probeBackend(url: string): Promise<boolean> {
  const probe = await fetch(`${url.replace(/\/+$/, "")}/health/live`, {
    signal: AbortSignal.timeout(4000),
  }).catch(() => null);
  return Boolean(probe && probe.ok);
}

function renderRouteContent(route: DesktopRoute) {
  switch (route.name) {
    case "settings":
      return <SettingsRoutePage />;
    case "billing":
      return <BillingRoutePage />;
    case "repositories":
      return <RepositoriesPage />;
    case "security":
      return <SecurityPage />;
    case "ci-monitor":
      return <CIMonitorPage />;
    case "pull-requests":
      return <PullRequestsPage />;
    case "integrations":
      return <IntegrationsPage />;
    case "mission-control":
      return <MissionControlPage />;
    case "control-plane":
      return <ControlPlanePage />;
    case "dashboard":
    default:
      return <OrionHomePage />;
  }
}

function DesktopShellContent() {
  const { user, signOut } = useAuth();
  const [currentRoute, setCurrentRoute] = useState<DesktopRoute>(() =>
    parseDesktopRoute(window.location.pathname + window.location.search)
  );
  const [backendUrl, setBackendUrl] = useState(() => api.baseUrl);
  const [dockerAvailable, setDockerAvailable] = useState(false);
  const [backendReachable, setBackendReachable] = useState(true);
  const [isModalOpen, setIsModalOpen] = useState(false);

  const refreshStatus = async (includeLocalRuntime = true) => {
    try {
      if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
        const { invoke } = await import("@tauri-apps/api/core");
        if (includeLocalRuntime) {
          const status = await invoke<{ docker_available: boolean }>("check_local_runtime_status");
          setDockerAvailable(status.docker_available);
        }
        const profile = await invoke<{ url: string }>("get_backend_target");
        // The Rust profile is the desktop's configured target. Re-align the API client
        // when it is healthy so a stale cached URL cannot silently break every data call.
        if (profile?.url && profile.url !== api.baseUrl && (await probeBackend(profile.url))) {
          api.baseUrl = profile.url;
          window.dispatchEvent(new CustomEvent("orion:backend-target-aligned", { detail: { url: profile.url } }));
        }
      }
    } catch {
      if (includeLocalRuntime) {
        setDockerAvailable(false);
      }
    } finally {
      // Report on the URL the API client actually uses, not a separate profile URL.
      setBackendUrl(api.baseUrl);
      const reachable = await probeBackend(api.baseUrl);
      setBackendReachable(reachable);
      if (reachable) {
        window.dispatchEvent(new CustomEvent("orion:backend-reachable", { detail: { url: api.baseUrl } }));
      }
    }
  };

  const navigateToSettings = (section = "general", highlight?: string) => {
    const current = window.location.pathname + window.location.search;
    if (!current.startsWith("/settings")) {
      try {
        sessionStorage.setItem("orion_last_non_settings_url", current || "/");
      } catch {
        // Ignore storage errors
      }
    }
    const params = new URLSearchParams({ section });
    if (highlight) params.set("highlight", highlight);
    const target = `/settings?${params.toString()}`;
    window.history.pushState(null, "", target);
    window.dispatchEvent(new PopStateEvent("popstate"));
  };

  useEffect(() => {
    if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
      // Reveal the dark-styled main window once React has painted to eliminate the white WebView flash.
      window.requestAnimationFrame(() => {
        void import("@tauri-apps/api/window")
          .then(async ({ getCurrentWindow }) => {
            const win = getCurrentWindow();
            if (!(await win.isMinimized().catch(() => false))) {
              await win.maximize().catch(() => {});
              await win.show().catch(() => {});
              await win.setFocus().catch(() => {});
            }
          })
          .catch(() => {});
      });

      window.__ORION_DESKTOP_BRIDGE__ = {
        openExternal: async (url: string) => {
          const { open } = await import("@tauri-apps/plugin-shell");
          await open(url);
        },
        listenDeepLink: async (cb: (payload: string) => void) => {
          const { listen } = await import("@tauri-apps/api/event");
          return listen<string>("deep-link-received", (ev) => cb(ev.payload));
        },
        syncTraySessions: async (sessions) => {
          const { invoke } = await import("@tauri-apps/api/core");
          await invoke("update_tray_sessions", { sessions });
        },
        listenTrayAction: async (cb) => {
          const { listen } = await import("@tauri-apps/api/event");
          return listen("tray-action", (ev) => cb(ev.payload as { type: "open-session" | "new-chat" | "navigate"; sessionId?: string; path?: string }));
        },
        requestNotificationPermission: async () => {
          const notif = await import("@tauri-apps/plugin-notification");
          if (await notif.isPermissionGranted()) return true;
          return (await notif.requestPermission()) === "granted";
        },
        sendNativeNotification: async ({ title, body, sessionId }) => {
          const { invoke } = await import("@tauri-apps/api/core");
          await invoke("send_orion_toast", {
            title,
            body,
            sessionId: sessionId ?? null,
          });
          return true;
        },
        windowControls: {
          minimize: async () => {
            const { getCurrentWindow } = await import("@tauri-apps/api/window");
            await getCurrentWindow().minimize();
          },
          toggleMaximize: async () => {
            const { getCurrentWindow } = await import("@tauri-apps/api/window");
            const win = getCurrentWindow();
            await win.toggleMaximize();
            return win.isMaximized();
          },
          isMaximized: async () => {
            const { getCurrentWindow } = await import("@tauri-apps/api/window");
            return getCurrentWindow().isMaximized();
          },
          close: async () => {
            const { getCurrentWindow } = await import("@tauri-apps/api/window");
            await getCurrentWindow().close();
          },
          onResized: async (cb: () => void) => {
            const { getCurrentWindow } = await import("@tauri-apps/api/window");
            return getCurrentWindow().onResized(cb);
          },
        },
      };
    }

    const timer = window.setTimeout(() => {
      void refreshStatus(true);
    }, 0);
    const interval = window.setInterval(() => {
      void refreshStatus(false);
    }, 20000);
    const handlePopState = () => {
      setCurrentRoute(parseDesktopRoute(window.location.pathname + window.location.search));
    };
    const handleOpenConnectionModal = () => setIsModalOpen(true);
    const handleOpenSettings = () => navigateToSettings("sandbox", "sandbox-limits");

    window.addEventListener("popstate", handlePopState);
    window.addEventListener("orion:open-connection-settings", handleOpenSettings);
    window.addEventListener("orion:open-backend-modal", handleOpenConnectionModal);

    let unlistenTray: (() => void) | undefined;
    let unlistenToastClick: (() => void) | undefined;
    let unlistenNotifAction: { unregister: () => Promise<void> } | undefined;
    const navigateFromToast = (sessionId?: string | null) => {
      const targetSession = sessionId || lastNotifiedSessionIdRef.current;
      if (targetSession) {
        const target = `/?session=${encodeURIComponent(targetSession)}`;
        window.history.pushState(null, "", target);
        window.dispatchEvent(new PopStateEvent("popstate"));
        window.dispatchEvent(
          new CustomEvent("orion:session-selected", {
            detail: { sessionId: targetSession },
          })
        );
      } else {
        window.history.pushState(null, "", "/security");
        window.dispatchEvent(new PopStateEvent("popstate"));
      }
    };
    if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
      import("@tauri-apps/api/event")
        .then(async ({ listen }) => {
          unlistenTray = await listen<{ type: string; sessionId?: string; path?: string }>("tray-action", (ev) => {
            const action = ev.payload;
            if (!action) return;
            if (action.type === "open-session" && action.sessionId) {
              const target = `/?session=${encodeURIComponent(action.sessionId)}`;
              window.history.pushState(null, "", target);
              window.dispatchEvent(new PopStateEvent("popstate"));
              window.dispatchEvent(
                new CustomEvent("orion:session-selected", {
                  detail: { sessionId: action.sessionId },
                })
              );
            } else if (action.type === "new-chat") {
              window.history.pushState(null, "", "/");
              window.dispatchEvent(new PopStateEvent("popstate"));
              window.dispatchEvent(new CustomEvent("orion:new-task"));
            } else if (action.type === "navigate" && action.path) {
              window.history.pushState(null, "", action.path);
              window.dispatchEvent(new PopStateEvent("popstate"));
            }
          });
          unlistenToastClick = await listen<string | null>("orion-toast-clicked", (ev) => {
            navigateFromToast(ev.payload);
          });
        })
        .catch(() => {});

      import("@tauri-apps/plugin-notification")
        .then(({ onAction }) =>
          onAction(async (actionEvent) => {
            try {
              const { getCurrentWindow } = await import("@tauri-apps/api/window");
              const win = getCurrentWindow();
              await win.unminimize();
              await win.show();
              await win.setFocus();
            } catch {
              // Ignore window focus errors
            }
            const extraSession =
              (actionEvent?.notification?.extra as { sessionId?: string } | undefined)?.sessionId || null;
            navigateFromToast(extraSession);
          })
        )
        .then((listener) => {
          unlistenNotifAction = listener;
        })
        .catch(() => {});
    }

    return () => {
      window.clearTimeout(timer);
      window.clearInterval(interval);
      window.removeEventListener("popstate", handlePopState);
      window.removeEventListener("orion:open-connection-settings", handleOpenSettings);
      window.removeEventListener("orion:open-backend-modal", handleOpenConnectionModal);
      if (unlistenTray) unlistenTray();
      if (unlistenToastClick) unlistenToastClick();
      if (unlistenNotifAction) {
        void unlistenNotifAction.unregister().catch(() => {});
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const notifPrefsRef = useRef<NotificationPreferencesData | null>(null);
  const autoEnabledNativeRef = useRef(false);
  const lastNotifiedSessionIdRef = useRef<string | null>(null);

  useEffect(() => {
    if (!user) return;

    let cancelled = false;
    const isOptedOut = () => {
      try {
        return window.localStorage.getItem(DESKTOP_OPT_OUT_STORAGE_KEY) === "1";
      } catch {
        return false;
      }
    };

    const ensurePrefs = async (): Promise<NotificationPreferencesData | null> => {
      try {
        const env = await api.getNotificationPreferences();
        let next = env.preferences;
        // Enable native desktop alerts once by default if user has never opted out on this device.
        if (
          !next.channels.desktop_native &&
          !autoEnabledNativeRef.current &&
          !isOptedOut()
        ) {
          autoEnabledNativeRef.current = true;
          try {
            const updated = await api.updateNotificationPreferences(
              { channels: { desktop_native: true } },
              env.version
            );
            next = updated.preferences;
          } catch {
            // Keep fetched prefs even if patch fails (e.g. concurrent edit)
          }
        }
        notifPrefsRef.current = next;
        return next;
      } catch {
        return notifPrefsRef.current;
      }
    };

    const checkForVulnerabilityPopups = async (refreshPrefs = false) => {
      if (cancelled) return;
      const prefs =
        refreshPrefs || !notifPrefsRef.current
          ? await ensurePrefs()
          : notifPrefsRef.current;
      if (cancelled) return;

      try {
        const res = await api.listNotifications(true);
        if (cancelled || !res.items?.length) return;

        const { ids: seenIds, hasSeed } = loadSeenNotificationIds();
        const { toNotify, nextSeenIds } = selectNewVulnerabilityPopups(
          res.items,
          seenIds,
          prefs,
          {
            isInitialSeed: !hasSeed,
            optedOut: isOptedOut(),
          }
        );
        saveSeenNotificationIds(nextSeenIds);

        const bridge = window.__ORION_DESKTOP_BRIDGE__;
        for (const item of toNotify) {
          const linkedSessionId = item.metadata_json?.session_id || null;
          if (linkedSessionId) {
            lastNotifiedSessionIdRef.current = linkedSessionId;
            window.dispatchEvent(
              new CustomEvent("orion:session-updated", {
                detail: { sessionId: linkedSessionId },
              })
            );
          }
          const payload = formatDesktopNotification(item);
          if (bridge?.sendNativeNotification) {
            await bridge
              .sendNativeNotification({ ...payload, sessionId: linkedSessionId })
              .catch(() => {});
          } else if ("Notification" in window && Notification.permission === "granted") {
            new Notification(payload.title, { body: payload.body });
          }
        }
      } catch {
        // Ignore transient poll errors while backend wakes or is offline
      }
    };

    const bootTimer = window.setTimeout(() => {
      void window.__ORION_DESKTOP_BRIDGE__?.requestNotificationPermission?.().catch(() => {});
      void checkForVulnerabilityPopups(true);
    }, 1500);
    const pollInterval = window.setInterval(() => {
      void checkForVulnerabilityPopups(false);
    }, 15000);
    const prefsRefreshInterval = window.setInterval(() => {
      void ensurePrefs();
    }, 120000);

    const handlePrefsUpdated = (ev: Event) => {
      const detail = (ev as CustomEvent<NotificationPreferencesData | undefined>).detail;
      if (detail) {
        notifPrefsRef.current = detail;
      } else {
        void ensurePrefs();
      }
    };
    const handleImmediateCheck = () => {
      void checkForVulnerabilityPopups(false);
    };

    window.addEventListener("orion:notification-prefs-updated", handlePrefsUpdated);
    window.addEventListener("orion:scan-completed", handleImmediateCheck);

    return () => {
      cancelled = true;
      window.clearTimeout(bootTimer);
      window.clearInterval(pollInterval);
      window.clearInterval(prefsRefreshInterval);
      window.removeEventListener("orion:notification-prefs-updated", handlePrefsUpdated);
      window.removeEventListener("orion:scan-completed", handleImmediateCheck);
    };
  }, [user]);

  const handleSaveBackend = async (newUrl: string) => {
    const cleanUrl = newUrl.trim().replace(/\/+$/, "");
    const previousUrl = backendUrl.trim().replace(/\/+$/, "");

    // Verify target identity and health before switching backend targets
    const probe = await fetch(`${cleanUrl}/health/live`, {
      signal: AbortSignal.timeout(5000),
    }).catch(() => null);
    if (!probe || !probe.ok) {
      throw new Error(`Unable to verify ORION API health at ${cleanUrl}. Check the URL and confirm the server is running.`);
    }
    const payload = await probe.json().catch(() => null);
    if (!payload || (payload.service !== "orion" && payload.service !== "orion-api")) {
      throw new Error(`Target at ${cleanUrl} did not identify itself as an ORION API server.`);
    }

    const switchingTarget = cleanUrl !== previousUrl;
    if (switchingTarget) {
      await signOut().catch(() => {});
    }

    if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
      const { invoke } = await import("@tauri-apps/api/core");
      await invoke("set_backend_target", { url: cleanUrl });
    }
    setBackendUrl(cleanUrl);
    api.baseUrl = cleanUrl;
    await refreshStatus(true);
  };

  return (
    <div
      className="flex h-screen w-screen flex-col overflow-hidden"
      style={{
        backgroundColor: "var(--orion-bg)",
        color: "var(--orion-text)",
      }}
    >
      <DesktopHeader
        backendUrl={backendUrl}
        isLocalBackend={backendUrl.includes("8001") || backendUrl.includes("localhost") || backendUrl.includes("127.0.0.1")}
        dockerAvailable={dockerAvailable}
        backendReachable={backendReachable}
        activeWorkspaceName={user?.workspaces?.[0]?.workspace_name ?? null}
        onOpenSettings={(section, highlight) => navigateToSettings(section || "sandbox", highlight)}
        onOpenConnectionModal={() => setIsModalOpen(true)}
        onRefreshStatus={() => void refreshStatus(true)}
      />

      <div className="flex-1 min-h-0 overflow-hidden relative">
        <AuthGate>
          <Suspense
            fallback={
              <div
                className="flex-1 h-full w-full"
                style={{ backgroundColor: "var(--orion-bg)" }}
              />
            }
          >
            {renderRouteContent(currentRoute)}
          </Suspense>
        </AuthGate>
      </div>

      <BackendConnectionModal
        isOpen={isModalOpen}
        currentUrl={backendUrl}
        onClose={() => setIsModalOpen(false)}
        onSave={handleSaveBackend}
      />

      <DraggableMascot />
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <ThemeProvider>
        <DesktopShellContent />
      </ThemeProvider>
    </AuthProvider>
  );
}
