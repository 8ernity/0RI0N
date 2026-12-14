/** Cross-environment helper for Desktop Tauri shell/events without bundling @tauri-apps inside apps/web. */

export interface TraySessionItem {
  id: string;
  title: string;
  subtitle?: string;
}

export interface TrayActionPayload {
  type: "open-session" | "new-chat" | "navigate";
  sessionId?: string;
  path?: string;
}

export interface OrionDesktopBridge {
  openExternal?: (url: string) => Promise<void>;
  listenDeepLink?: (cb: (payload: string) => void) => Promise<() => void>;
  syncTraySessions?: (sessions: TraySessionItem[]) => Promise<void>;
  listenTrayAction?: (cb: (payload: TrayActionPayload) => void) => Promise<() => void>;
  requestNotificationPermission?: () => Promise<boolean>;
  sendNativeNotification?: (payload: {
    title: string;
    body: string;
    sessionId?: string | null;
  }) => Promise<boolean>;
  windowControls?: {
    minimize: () => Promise<void>;
    toggleMaximize: () => Promise<boolean>;
    isMaximized: () => Promise<boolean>;
    close: () => Promise<void>;
    onResized: (cb: () => void) => Promise<() => void>;
  };
}

declare global {
  interface Window {
    __ORION_DESKTOP_BRIDGE__?: OrionDesktopBridge;
  }
}

export async function openExternalUrl(url: string): Promise<void> {
  if (typeof window !== "undefined") {
    const bridge = window.__ORION_DESKTOP_BRIDGE__;
    if (bridge?.openExternal) {
      await bridge.openExternal(url);
      return;
    }
    window.open(url, "_blank");
  }
}

export async function listenDesktopDeepLink(
  callback: (payload: string) => void
): Promise<() => void> {
  if (typeof window === "undefined") return () => {};
  const bridge = window.__ORION_DESKTOP_BRIDGE__;
  if (bridge?.listenDeepLink) {
    return bridge.listenDeepLink(callback);
  }
  return () => {};
}

export async function syncDesktopTraySessions(sessions: TraySessionItem[]): Promise<void> {
  if (typeof window === "undefined") return;
  const bridge = window.__ORION_DESKTOP_BRIDGE__;
  if (bridge?.syncTraySessions) {
    await bridge.syncTraySessions(sessions).catch(() => {});
  }
}

export async function listenDesktopTrayAction(
  callback: (payload: TrayActionPayload) => void
): Promise<() => void> {
  if (typeof window === "undefined") return () => {};
  const bridge = window.__ORION_DESKTOP_BRIDGE__;
  if (bridge?.listenTrayAction) {
    return bridge.listenTrayAction(callback);
  }
  return () => {};
}

export async function requestDesktopNotificationPermission(): Promise<boolean> {
  if (typeof window === "undefined") return false;
  const bridge = window.__ORION_DESKTOP_BRIDGE__;
  if (bridge?.requestNotificationPermission) {
    return bridge.requestNotificationPermission().catch(() => false);
  }
  if ("Notification" in window) {
    const perm = await Notification.requestPermission().catch(() => "denied" as NotificationPermission);
    return perm === "granted";
  }
  return false;
}

export async function sendDesktopNativeNotification(
  title: string,
  body: string,
  sessionId?: string | null
): Promise<boolean> {
  if (typeof window === "undefined") return false;
  const bridge = window.__ORION_DESKTOP_BRIDGE__;
  if (bridge?.sendNativeNotification) {
    return bridge.sendNativeNotification({ title, body, sessionId }).catch(() => false);
  }
  if ("Notification" in window && Notification.permission === "granted") {
    new Notification(title, { body });
    return true;
  }
  return false;
}
