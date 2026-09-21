"use client";

import Link from "next/link";
import { LogOut, LogIn, Settings, UserRound } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth";

/**
 * Header identity chip: avatar + sign-out for browser users, a Sign-in
 * button when anonymous. API-key-only operators see the neutral key state.
 */
export function UserMenu() {
  const { user, status, signIn, signOut } = useAuth();

  if (status === "loading") {
    return <div className="size-8 animate-pulse rounded-full bg-white/10" aria-hidden />;
  }

  if (!user) {
    return (
      <Button
        size="sm"
        onClick={() => signIn("/")}
        className="gap-1.5 rounded-lg border border-white/10 bg-white/5 text-foreground hover:bg-white/10"
        variant="secondary"
      >
        <LogIn className="size-3.5" />
        Sign in
      </Button>
    );
  }

  const initials = (user.name ?? user.email)
    .split(/[\s@._]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");

  return (
    <div className="flex items-center gap-1">
      <Link
        href="/settings"
        title={`${user.email}${user.is_admin ? " (admin)" : ""} — settings`}
        className="group flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.04] py-1 pl-1 pr-2.5 transition-colors hover:border-emerald-400/30 hover:bg-white/[0.08]"
      >
        {user.avatar_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={user.avatar_url}
            alt=""
            referrerPolicy="no-referrer"
            className="size-6 rounded-full object-cover ring-1 ring-white/20"
          />
        ) : (
          <span className="flex size-6 items-center justify-center rounded-full bg-gradient-to-br from-emerald-500 to-teal-500 text-[0.65rem] font-bold text-white">
            {initials || <UserRound className="size-3.5" />}
          </span>
        )}
        <span className="hidden max-w-[9rem] truncate text-xs font-medium sm:block">
          {user.name ?? user.email}
        </span>
        {user.email === "dev@creatoros.local" ? (
          <span className="hidden rounded-md bg-amber-400/15 px-1.5 py-0.5 text-[0.6rem] font-semibold uppercase tracking-wide text-amber-300 md:block">
            dev mode
          </span>
        ) : user.is_admin ? (
          <span className="hidden rounded-md bg-emerald-400/15 px-1.5 py-0.5 text-[0.6rem] font-semibold uppercase tracking-wide text-emerald-300 md:block">
            admin
          </span>
        ) : null}
      </Link>
      <Button
        variant="ghost"
        size="icon"
        aria-label="Sign out"
        title="Sign out"
        onClick={() => void signOut()}
        className="text-muted-foreground hover:text-foreground"
      >
        <LogOut className="size-4" />
      </Button>
      <Button asChild variant="ghost" size="icon" aria-label="Settings" className="hidden text-muted-foreground hover:text-foreground lg:inline-flex">
        <Link href="/settings">
          <Settings className="size-4" />
        </Link>
      </Button>
    </div>
  );
}
