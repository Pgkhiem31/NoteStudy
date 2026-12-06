import type { SupabaseClient } from "@supabase/supabase-js";

interface AuthConfiguration {
  mode: "local" | "supabase";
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

export async function accessToken() {
  return (await client?.auth.getSession())?.data.session?.access_token;
}
