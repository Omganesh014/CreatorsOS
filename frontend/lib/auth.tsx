"use client";

import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  fetchAuthMode,
  fetchMe,
  refreshMediaToken,
  setMediaToken,
  signInUrl,
  signOut as apiSignOut,
  type AuthMode,
} from "./api";
import type { User } from "./types";

type AuthStatus = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  user: User | null;
  status: AuthStatus;
  /** Active backend auth mode ("dev" injects the dev user — no login). */
  mode: AuthMode | null;
  /** Full-page redirect into the backend's OAuth flow (no-op in dev). */
  signIn: (nextPath?: string) => void;
  signOut: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [mode, setMode] = useState<AuthMode | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");
  const router = useRouter();

  const applyUser = useCallback(async () => {
    // Works in both modes: in AUTH_MODE=dev the backend injects the dev
    // user, so /auth/me answers without any cookie.
    const me = await fetchMe();
    setUser(me);
    setStatus(me ? "authenticated" : "anonymous");
    if (me) await refreshMediaToken(); // enables protected <img>/<video> URLs
    else setMediaToken(null);
  }, []);

  useEffect(() => {
    let ignore = false;
    void (async () => {
      const { mode: activeMode } = await fetchAuthMode();
      if (ignore) return;
      setMode(activeMode);
      await applyUser();
    })();
    return () => {
      ignore = true;
    };
  }, [applyUser]);

  // Re-check when the tab regains focus — cheap way to pick up a sign-in
  // that completed in another tab or after the OAuth redirect round-trip.
  useEffect(() => {
    if (mode === "dev") return; // nothing to re-check in login-free mode
    const onFocus = () => void applyUser();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [mode, applyUser]);

  const signIn = useCallback(
    (nextPath?: string) => {
      if (mode === "dev") return; // dev mode: already authenticated
      // The backend owns the OAuth flow: it redirects to Google and back.
      window.location.href = signInUrl(nextPath);
    },
    [mode],
  );

  const signOut = useCallback(async () => {
    if (mode === "oauth") await apiSignOut();
    setUser(null);
    setStatus(mode === "dev" ? "authenticated" : "anonymous");
    setMediaToken(null);
    router.refresh();
  }, [mode, router]);

  const value = useMemo(
    () => ({ user, status, mode, signIn, signOut, refresh: applyUser }),
    [user, status, mode, signIn, signOut, applyUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

/**
 * Renders children only once the session check finished, so artifact URLs
 * built by the page always include the signed media token when one exists.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  if (status === "loading") {
    return (
      <div className="flex min-h-[50vh] items-center justify-center">
        <div
          className="size-8 animate-spin rounded-full border-2 border-emerald-400/30 border-t-emerald-400"
          role="status"
          aria-label="Checking your session"
        />
      </div>
    );
  }
  return <>{children}</>;
}

