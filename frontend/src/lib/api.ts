export class ApiError extends Error {
  status: number;
  data: any;
  constructor(status: number, data: any) {
    super(typeof data?.detail === "string" ? data.detail : Array.isArray(data?.detail) ? data.detail.join(" ") : "Something went wrong. Please try again.");
    this.status = status;
    this.data = data;
  }
  field(name: string): string | undefined {
    const v = this.data?.[name];
    if (!v) return undefined;
    return Array.isArray(v) ? v.join(" ") : typeof v === "string" ? v : JSON.stringify(v);
  }
  /** Flat list of all messages (for forms without per-field slots). */
  messages(): string[] {
    if (!this.data || typeof this.data !== "object") return [this.message];
    const out: string[] = [];
    for (const [k, v] of Object.entries(this.data)) {
      const msg = Array.isArray(v) ? v.join(" ") : typeof v === "string" ? v : "";
      if (msg) out.push(k === "detail" || k === "non_field_errors" ? msg : `${k.replace(/_/g, " ")}: ${msg}`);
    }
    return out.length ? out : [this.message];
  }
}

function csrf(): string {
  if (typeof document === "undefined") return "";
  const m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

// Per-page identity stops stale tabs writing to a different assisted profile.
let assistedAccount = "";
export function accessAccount() { return assistedAccount; }

let csrfReady: Promise<void> | null = null;
async function ensureCsrf() {
  if (csrf()) return;
  csrfReady ??= fetch("/api/v1/auth/csrf", { credentials: "include" }).then(() => undefined);
  await csrfReady;
}

export async function api<T = any>(path: string, opts: { method?: string; body?: any; form?: FormData } = {}): Promise<T> {
  const method = opts.method || (opts.body || opts.form ? "POST" : "GET");
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") {
    if (assistedAccount) headers["X-Assist-Account"] = assistedAccount;
    await ensureCsrf();
    headers["X-CSRFToken"] = csrf();
  }
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  const res = await fetch(`/api/v1${path}`, { method, headers, body, credentials: "include" });
  if (res.status === 204) return undefined as T;
  let data: any = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) throw new ApiError(res.status, data);
  if (path === "/auth/me") assistedAccount = data?.assisted ? data.id : "";
  return data as T;
}

/** Server-side fetch for public, cacheable data (site config, packages, featured). */
export async function serverGet<T = any>(path: string, revalidate = 60): Promise<T | null> {
  const base = process.env.INTERNAL_API_URL || "http://127.0.0.1:8000";
  try {
    const res = await fetch(`${base}/api/v1${path}`, { next: { revalidate }, headers: { Accept: "application/json" } });
    if (!res.ok) return null;
    return (await res.json()) as T;
  } catch {
    return null;
  }
}
