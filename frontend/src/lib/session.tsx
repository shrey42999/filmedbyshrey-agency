"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "./api";

export type Me = {
  authenticated: boolean;
  assisted?: boolean;
  id?: string;
  email?: string;
  phone?: string;
  role?: "model" | "client" | "staff" | "admin" | "superadmin";
  email_verified?: boolean;
  is_staff?: boolean;
  unread_notifications?: number;
  model?: { public_id: string; status: string; display_name: string };
  organization?: { id: string; name: string; status: string };
};

export type Site = {
  agency_name: string;
  tagline: string;
  photography_partner: string;
  support_email: string;
  support_phone: string;
  whatsapp_number: string;
  office_city: string;
  guest_access: "preview" | "login" | "open";
  price_visibility: string;
  min_model_age: number;
  featured_policy_text: string;
  enquiry_ack_text: string;
  portfolio_ack_text: string;
  appearance_filter_enabled: boolean;
  hero_image: string | null;
  hero_image_alt: string;
};

export type Catalog = {
  states: { id: number; name: string; slug: string }[];
  cities: { id: number; name: string; slug: string; parent_id: number }[];
  areas: { id: number; name: string; slug: string; parent_id: number }[];
  languages: { id: number; name: string; code: string }[];
  categories: { id: number; name: string; slug: string }[];
};

type Ctx = { me: Me | null; site: Site | null; refresh: () => Promise<void>; logout: () => Promise<void> };
const SessionCtx = createContext<Ctx>({ me: null, site: null, refresh: async () => {}, logout: async () => {} });

export function SessionProvider({ children, site }: { children: React.ReactNode; site: Site | null }) {
  const [me, setMe] = useState<Me | null>(null);
  const refresh = useCallback(async () => {
    try {
      setMe(await api<Me>("/auth/me"));
    } catch {
      setMe({ authenticated: false });
    }
  }, []);
  const logout = useCallback(async () => {
    await api("/auth/logout", { method: "POST" });
    setMe({ authenticated: false });
    window.location.href = "/";
  }, []);
  useEffect(() => {
    refresh();
  }, [refresh]);
  return <SessionCtx.Provider value={{ me, site, refresh, logout }}>{children}</SessionCtx.Provider>;
}

export const useSession = () => useContext(SessionCtx);

let catalogPromise: Promise<Catalog> | null = null;
export function useCatalog(): Catalog | null {
  const [c, setC] = useState<Catalog | null>(null);
  useEffect(() => {
    catalogPromise ??= api<Catalog>("/catalog");
    catalogPromise.then(setC).catch(() => (catalogPromise = null));
  }, []);
  return c;
}

export function useApi<T>(path: string | null, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<any>(null);
  const [loading, setLoading] = useState(!!path);
  const load = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    setError(null);
    try {
      setData(await api<T>(path));
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => {
    load();
  }, [load]);
  return { data, error, loading, reload: load, setData };
}
