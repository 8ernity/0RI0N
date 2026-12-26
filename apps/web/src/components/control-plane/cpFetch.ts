import { api } from "../../lib/api-client";
import { getSupabaseAccessToken } from "../../lib/supabase";

export async function cpFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const base = (api.baseUrl || "").replace(/\/+$/, "");
  const headers = new Headers(init?.headers || {});
  if (!headers.has("Content-Type") && init?.body) {
    headers.set("Content-Type", "application/json");
  }
  if (!headers.has("Authorization")) {
    const sbToken = getSupabaseAccessToken();
    const desktopToken =
      typeof localStorage !== "undefined"
        ? localStorage.getItem("orion_desktop_session_token")
        : null;
    const bearer = sbToken || desktopToken;
    if (bearer) {
      headers.set("Authorization", `Bearer ${bearer}`);
    }
  }
  const method = (init?.method || "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    let csrfToken: string | null = null;
    if (typeof document !== "undefined") {
      const match = document.cookie.match(/(?:^|;\s*)orion_csrf=([^;]+)/);
      if (match) {
        csrfToken = decodeURIComponent(match[1]);
      }
    }
    if (!csrfToken && typeof localStorage !== "undefined") {
      csrfToken = localStorage.getItem("orion_csrf_token");
    }
    if (csrfToken) {
      headers.set("X-CSRF-Token", csrfToken);
    }
  }
  const res = await fetch(`${base}/api/v1/control-plane${path}`, {
    ...init,
    credentials: "include",
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(text || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}
