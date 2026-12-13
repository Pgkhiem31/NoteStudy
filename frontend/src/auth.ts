import type { SupabaseClient } from "@supabase/supabase-js";

interface AuthConfiguration {
  url?: string | null;
  key?: string | null;
}

let client: SupabaseClient | undefined;
let configuration: Promise<AuthConfiguration> | undefined;

export function loadAuth() {
  configuration ??= (async () => {
    const response = await fetch("/auth/config", { cache: "no-store" });
    if (!response.ok) throw new Error("Không tải được cấu hình đăng nhập.");
    const config: AuthConfiguration = await response.json();
    if (config.url && config.key) {
      const { createClient } = await import("@supabase/supabase-js");
      client = createClient(config.url, config.key, { auth: { flowType: "pkce" } });
    }
    return config;
  })();
  return configuration;
}

export const authClient = () => client;

// Indexing runs on the server with the token of the request that started it, for up to several minutes.
const MIN_TOKEN_LIFETIME_MS = 15 * 60 * 1000;

export async function accessToken(refreshForIndexing = false) {
  if (!client) return undefined;
  const session = (await client.auth.getSession()).data.session;
  const minimum = Math.min(MIN_TOKEN_LIFETIME_MS, (session?.expires_in ?? 0) * 900);
  if (refreshForIndexing && session?.expires_at && session.expires_at * 1000 - Date.now() < minimum) {
    // A failed refresh keeps the current token: the request then fails or succeeds as before.
    const refreshed = (await client.auth.refreshSession()).data.session;
    if (refreshed) return refreshed.access_token;
  }
  return session?.access_token;
}
