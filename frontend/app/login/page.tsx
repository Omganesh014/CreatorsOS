"use client";

import { useEffect } from "react";
import Link from "next/link";
import { ArrowLeft, Clapperboard, KeyRound, ShieldCheck, Sparkles, Zap } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" aria-hidden>
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.25-4.53 6.16-4.53z"
      />
      <path
        fill="#4285F4"
        d="M23.49 12.27c0-.79-.07-1.54-.19-2.27H12v4.51h6.47a5.57 5.57 0 0 1-2.4 3.58l3.58 2.78c2.08-1.92 3.84-4.74 3.84-8.6z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.09a6.6 6.6 0 0 1 0-4.18L2.18 7.07a10.9 10.9 0 0 0 0 9.86l3.66-2.84z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.58-2.78c-.98.66-2.23 1.06-3.7 1.06-2.91 0-5.29-1.93-6.16-4.53l-3.66 2.84C3.99 20.53 7.7 23 12 23z"
      />
    </svg>
  );
}

const FEATURES = [
  { icon: Zap, text: "Six answers in, a finished video package out" },
  { icon: ShieldCheck, text: "Your projects stay private to your account" },
];

export default function LoginPage() {
  const { status, signIn } = useAuth();

  // Already signed in? Straight to the dashboard.
  useEffect(() => {
    if (status === "authenticated") window.location.replace("/");
  }, [status]);

  return (
    <div className="mx-auto flex min-h-[70vh] w-full max-w-md flex-col justify-center">
      <Card className="overflow-hidden rounded-3xl border-white/10 bg-card/70 shadow-2xl shadow-emerald-950/30 backdrop-blur-xl">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-32 bg-gradient-to-b from-emerald-500/15 via-teal-500/8 to-transparent" />
        <CardHeader className="relative items-center space-y-3 pb-2 pt-8 text-center">
          <span className="flex size-12 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-500 via-teal-500 to-sky-500 shadow-lg shadow-emerald-500/30">
            <Clapperboard className="size-6 text-white" />
          </span>
          <CardTitle className="font-heading text-2xl font-bold tracking-tight">
            Sign in to Creator<span className="text-gradient">OS</span>
          </CardTitle>
          <CardDescription className="max-w-xs text-pretty">
            One account for every project — researched, scripted, narrated and rendered by your
            private AI studio.
          </CardDescription>
        </CardHeader>

        <CardContent className="relative space-y-5 pb-8">
          <Button
            size="lg"
            disabled={status === "loading"}
            onClick={() => signIn("/")}
            className="w-full rounded-xl border border-black/5 bg-white text-sm font-semibold text-neutral-800 shadow-lg transition-all hover:bg-neutral-100 hover:shadow-xl active:scale-[0.99]"
          >
            <GoogleIcon />
            Continue with Google
          </Button>

          <ul className="space-y-2">
            {FEATURES.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-2.5 text-xs text-muted-foreground">
                <Icon className="size-3.5 shrink-0 text-emerald-300" />
                {text}
              </li>
            ))}
          </ul>

          <div className="rounded-xl border border-white/10 bg-white/[0.03] p-3 text-center text-xs text-muted-foreground">
            Running headless automations instead?{" "}
            <Link href="/settings" className="font-medium text-emerald-300 underline-offset-2 hover:underline">
              Use an API key
            </Link>{" "}
            <KeyRound className="mb-0.5 inline size-3" />
          </div>
        </CardContent>
      </Card>

      <p className="mt-6 flex items-center justify-center gap-1.5 text-center text-xs text-muted-foreground/70">
        <Sparkles className="size-3.5" />
        Mock mode works without any provider keys — try it free.
      </p>

      <div className="mt-4 flex justify-center">
        <Button asChild variant="ghost" size="sm" className="text-muted-foreground">
          <Link href="/">
            <ArrowLeft className="size-3.5" />
            Back to projects
          </Link>
        </Button>
      </div>
    </div>
  );
}
