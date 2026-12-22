"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, post } from "./api";

export type StaffMe = { name: string; email: string; roles: { code: string; label: string }[]; two_factor: boolean; areas: { members?: boolean; applications: boolean; works: boolean; iswc: boolean; catalogues: boolean; imports: boolean; signatures: boolean; payments: boolean; royalties: boolean; pay_members?: boolean; audit: boolean; users?: boolean; disputes?: boolean; transfers?: boolean; estates?: boolean; emails?: boolean; wipo?: boolean; wipo_names?: boolean; wipo_claims?: boolean; kyc?: boolean; estate_claims?: boolean; estate_manage?: boolean; estate_pay?: boolean } };
type Ctx = { me: StaffMe | null; loading: boolean; denied: boolean; refresh: () => Promise<void>; logout: () => Promise<void> };
const C = createContext<Ctx | null>(null);

export function StaffProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<StaffMe | null>(null);
  const [loading, setLoading] = useState(true);
  const [denied, setDenied] = useState(false);
  const refresh = useCallback(async () => {
    try { setMe(await api<StaffMe>("/staff/me/")); setDenied(false); }
    catch (e) { if (e instanceof ApiError && e.status === 403) setDenied(true); setMe(null); }
    finally { setLoading(false); }
  }, []);
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { void refresh(); }, [refresh]);
  const logout = useCallback(async () => {
    try { await post("/api/auth/logout/"); } catch { /* token may already be gone */ }
    setMe(null); setDenied(false);
  }, []);
  const v = useMemo(() => ({ me, loading, denied, refresh, logout }), [me, loading, denied, refresh, logout]);
  return <C.Provider value={v}>{children}</C.Provider>;
}
export function useStaff() { const c = useContext(C); if (!c) throw new Error("useStaff outside StaffProvider"); return c; }

export type Page<T> = { total: number; page: number; pages: number; results: T[] };
