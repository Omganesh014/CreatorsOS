import type { Metadata } from "next";
import Link from "next/link";
import { Clapperboard, Sparkles } from "lucide-react";
import { Inter, JetBrains_Mono } from "next/font/google";
import { Toaster } from "sonner";

import "./globals.css";

import { UserMenu } from "@/components/user-menu";
import { AuthGate, AuthProvider } from "@/lib/auth";
import { QueryProvider } from "@/lib/query";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
});

const jetbrains = JetBrains_Mono({
  variable: "--font-jetbrains",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "CreatorOS",
    template: "%s — CreatorOS",
  },
  description: "AI-powered multi-agent pipeline for YouTube content.",
};

export default function RootLayout(props: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`dark ${inter.variable} ${jetbrains.variable} h-full antialiased`}
    >
      <body className="flex min-h-full flex-col">
        <AuthProvider>
        <div className="creatoros-backdrop" aria-hidden>
          <div
            className="aurora-orb left-[-10%] top-[-20%] size-[42rem]"
            style={{ background: "oklch(0.62 0.13 175 / 0.4)" }}
          />
          <div
            className="aurora-orb right-[-12%] top-[10%] size-[36rem]"
            style={{
              background: "oklch(0.58 0.12 215 / 0.32)",
              animationDelay: "-8s",
            }}
          />
          <div
            className="aurora-orb bottom-[-30%] left-[30%] size-[40rem]"
            style={{
              background: "oklch(0.6 0.12 150 / 0.26)",
              animationDelay: "-16s",
            }}
          />
        </div>

        <header className="sticky top-0 z-20 border-b border-white/5 bg-background/70 backdrop-blur-xl">
          <div className="mx-auto flex h-14 w-full max-w-6xl items-center justify-between px-4 sm:h-16 sm:px-6">
            <Link href="/" className="group flex items-center gap-2.5">
              <span className="flex size-8 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-500 via-teal-500 to-sky-500 shadow-lg shadow-emerald-500/25 transition-transform group-hover:scale-105">
                <Clapperboard className="size-4.5 text-white" />
              </span>
              <span className="font-heading text-base font-semibold tracking-tight">
                Creator<span className="text-gradient">OS</span>
              </span>
            </Link>
            <nav className="flex items-center gap-1.5 text-sm text-muted-foreground">
              <Link
                href="/"
                className="hidden rounded-lg px-3 py-1.5 transition-colors hover:bg-white/5 hover:text-foreground sm:inline-block"
              >
                Projects
              </Link>
              <Link
                href="/new"
                className="flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-emerald-500 to-teal-500 px-2.5 py-1.5 font-medium text-white shadow-md shadow-emerald-600/20 transition-all hover:shadow-emerald-500/40 hover:brightness-110 sm:px-3"
              >
                <Sparkles className="size-3.5" />
                <span className="hidden sm:inline">New project</span>
              </Link>
              <UserMenu />
            </nav>
          </div>
        </header>

        <main className="flex-1 px-4 py-6 sm:px-6 sm:py-10">
          <AuthGate>
            <QueryProvider>{props.children}</QueryProvider>
          </AuthGate>
        </main>

        <footer className="border-t border-white/5 py-6">
          <p className="mx-auto max-w-6xl px-4 text-center text-xs text-muted-foreground/70">
            CreatorOS — six answers in, a researched, narrated, captioned video package out.
          </p>
        </footer>
        </AuthProvider>

        <Toaster position="bottom-right" richColors />
      </body>
    </html>
  );
}
