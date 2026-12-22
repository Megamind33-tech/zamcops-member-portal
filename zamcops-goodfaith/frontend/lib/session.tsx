"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, post } from "./api";
import type { Member } from "./types";

/** A second step after the password: a code from the email, or from an authenticator app. */
export type Step = { token: string; to: string | null };

type Ctx = {
  member: Member | null;
  loading: boolean;
  notMember: boolean;
  login: (email: string, password: string) => Promise<Step | null>;
  confirm: (step: Step, code: string) => Promise<void>;
  adopt: () => Promise<void>;
  refresh: () => Promise<Member | null>;
  logout: () => Promise<void>;
};
const SessionCtx = createContext<Ctx | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [member, setMember] = useState<Member | null>(null);
  const [loading, setLoading] = useState(true);
  const [notMember, setNotMember] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const m = await api<Member>("/me/");
      setMember(m);
      setNotMember(false);
      return m;
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) setNotMember(true);
      /* 401/404: not signed in (or the session expired) */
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

  const adopt = useCallback(async () => {
    await refresh();
  }, [refresh]);

  const login = useCallback(async (email: string, password: string) => {
    const r = await post<{ token?: string; requires_2fa?: boolean; requires_code?: boolean; pending_token?: string; to?: string }>("/api/auth/login/", { username: email.trim().toLowerCase(), password });
    if (r.pending_token) return { token: r.pending_token, to: r.requires_code ? r.to ?? "" : null };
    await adopt();
    return null;
  }, [adopt]);

  const confirm = useCallback(async (step: Step, code: string) => {
    await post(step.to === null ? "/api/auth/2fa/verify/" : "/api/auth/code/verify/", { pending_token: step.token, code });
    await adopt();
  }, [adopt]);

  const logout = useCallback(async () => {
    try { await post("/api/auth/logout/"); } catch { /* token may already be invalid */ }
    setMember(null);
    setNotMember(false);
  }, []);

  const value = useMemo(() => ({ member, loading, notMember, login, confirm, adopt, refresh, logout }), [member, loading, notMember, login, confirm, adopt, refresh, logout]);
  return <SessionCtx.Provider value={value}>{children}</SessionCtx.Provider>;
}

export function useSession() {
  const c = useContext(SessionCtx);
  if (!c) throw new Error("useSession outside SessionProvider");
  return c;
}
