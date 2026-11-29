import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, tokenStore } from "../lib/api";
import type { LoginResponse, Role, User } from "../lib/types";

const RANK: Record<Role, number> = { viewer: 1, operator: 2, admin: 3 };

interface AuthValue {
  user: User | null;
  authRequired: boolean;
  ready: boolean;
  expiredMessage: string | null;
  login: (username: string, password: string) => Promise<User>;
  enterDemo: (role: Role) => Promise<User>;
  logout: () => Promise<void>;
  can: (minimum: Role) => boolean;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [authRequired, setAuthRequired] = useState(false);
  const [ready, setReady] = useState(false);
  const [expiredMessage, setExpiredMessage] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const me = await api.get<{ user: User; session_expires_at: string | null; auth_required?: boolean }>("/api/auth/me");
      setUser(me.user);
      setAuthRequired(Boolean(me.auth_required ?? false));
    } catch {
      setUser(null);
      setAuthRequired(true);
    }
  }, []);

  useEffect(() => {
    refresh().finally(() => setReady(true));
  }, [refresh]);

  useEffect(() => {
    const onExpired = (event: Event) => {
      setUser(null);
      setExpiredMessage((event as CustomEvent<string>).detail || "Your session has expired. Please sign in again.");
    };
    window.addEventListener("rtvis:session-expired", onExpired);
    return () => window.removeEventListener("rtvis:session-expired", onExpired);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const response = await api.post<LoginResponse>("/api/auth/login", { username, password });
    tokenStore.set(response.token);
    setUser(response.user);
    setExpiredMessage(null);
    return response.user;
  }, []);

  const enterDemo = useCallback(async (role: Role) => {
    const response = await api.post<LoginResponse>("/api/auth/demo", { role });
    tokenStore.set(response.token);
    setUser(response.user);
    setExpiredMessage(null);
    return response.user;
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.post("/api/auth/logout");
    } catch {
      /* session may already be gone */
    }
    tokenStore.clear();
    setUser(null);
  }, []);

  const can = useCallback((minimum: Role) => (user ? RANK[user.role] >= RANK[minimum] : false), [user]);

  const value = useMemo(
    () => ({ user, authRequired, ready, expiredMessage, login, enterDemo, logout, can, refresh }),
    [user, authRequired, ready, expiredMessage, login, enterDemo, logout, can, refresh],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
