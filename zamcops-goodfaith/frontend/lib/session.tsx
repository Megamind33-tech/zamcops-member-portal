"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, post, tokenStore } from "./api";
import type { Member } from "./types";

type Ctx = {
  member: Member | null;
  loading: boolean;
  notMember: boolean;
  login: (email: string, password: string) => Promise<void>;
  adopt: (token: string) => Promise<void>;
  refresh: () => Promise<Member | null>;
  logout: () => Promise<void>;
};
const SessionCtx = createContext<Ctx | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [member, setMember] = useState<Member | null>(null);
  const [loading, setLoading] = useState(true);
  const [notMember, setNotMember] = useState(false);

  const refresh = useCallback(async () => {
    if (!tokenStore.get()) {
      setMember(null);
      setLoading(false);
      return null;
    }
    try {
      const m = await api<Member>("/me/");
      setMember(m);
      setNotMember(false);
      return m;
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) setNotMember(true);
      else if (e instanceof ApiError && (e.status === 401 || e.status === 404)) tokenStore.clear();
      // A dropped connection (or leaving the page mid-request) must not sign anyone out.
      setMember(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  const adopt = useCallback(async (token: string) => {
    tokenStore.set(token);
    await refresh();
  }, [refresh]);

  const login = useCallback(async (email: string, password: string) => {
    const r = await post<{ token?: string; requires_2fa?: boolean }>("/api/auth/login/", { username: email.trim().toLowerCase(), password });
    if (!r.token) throw new ApiError("This account needs two-factor sign-in. Staff sign in at the ZAMCOPS admin.", 400);
    await adopt(r.token);
  }, [adopt]);

  const logout = useCallback(async () => {
    try { await post("/api/auth/logout/"); } catch { /* token may already be invalid */ }
    tokenStore.clear();
    setMember(null);
    setNotMember(false);
  }, []);

  const value = useMemo(() => ({ member, loading, notMember, login, adopt, refresh, logout }), [member, loading, notMember, login, adopt, refresh, logout]);
  return <SessionCtx.Provider value={value}>{children}</SessionCtx.Provider>;
}

export function useSession() {
  const c = useContext(SessionCtx);
  if (!c) throw new Error("useSession outside SessionProvider");
  return c;
}
