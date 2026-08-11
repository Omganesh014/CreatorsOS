import type { Metadata } from "next";
import Link from "next/link";
import { Clapperboard } from "lucide-react";
import { Geist, Geist_Mono } from "next/font/google";
import { Toaster } from "sonner";

import "./globals.css";

import { QueryProvider } from "@/lib/query";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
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
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <header className="sticky top-0 z-10 border-b bg-background/80 backdrop-blur">
          <div className="mx-auto flex h-14 w-full max-w-5xl items-center justify-between px-4">
            <Link href="/" className="flex items-center gap-2 font-semibold">
              <Clapperboard className="size-5 text-primary" />
              CreatorOS
            </Link>
            <nav className="flex items-center gap-4 text-sm text-muted-foreground">
              <Link href="/" className="transition-colors hover:text-foreground">
                Projects
              </Link>
              <Link href="/new" className="transition-colors hover:text-foreground">
                New project
              </Link>
            </nav>
          </div>
        </header>
        <main className="flex-1 px-4 py-8">
          <QueryProvider>{props.children}</QueryProvider>
        </main>
        <Toaster position="bottom-right" richColors />
      </body>
    </html>
  );
}