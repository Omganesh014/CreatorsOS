import { cookies } from "next/headers";
import Link from "next/link";
import { ArrowRight, CalendarClock, Plus, Sparkles, Video } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

import { listProjects } from "@/lib/api";
import { AGENT_ACCENTS, AGENT_META, AGENT_ORDER } from "@/lib/pipeline";
import type { Project } from "@/lib/types";

export const dynamic = "force-dynamic";

const CARD_GRADIENTS = [
  "from-emerald-500/20 via-teal-500/12 to-transparent",
  "from-sky-500/20 via-cyan-500/12 to-transparent",
  "from-amber-500/15 via-yellow-500/10 to-transparent",
  "from-teal-500/20 via-emerald-500/12 to-transparent",
  "from-rose-500/15 via-orange-500/10 to-transparent",
];

export default async function DashboardPage() {
  let projects: Project[] = [];
  let error: string | null = null;
  try {
    const cookieStore = await cookies();
    const cookieHeader = cookieStore.toString();
    const page = await listProjects(50, 0, cookieHeader);
    projects = page.items;
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-12">
      {/* ------------------------------------------------ hero */}
      <section className="space-y-6 pt-4 text-center sm:pt-12">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/20 bg-emerald-400/10 px-3 py-1 text-xs font-medium text-emerald-200 backdrop-blur">
          <Sparkles className="size-3.5 text-emerald-300" />
          14 specialized agents · one pipeline
        </span>
        <div className="space-y-3">
          <h1 className="font-heading mx-auto max-w-3xl text-3xl font-bold leading-[1.12] tracking-tight text-balance sm:text-4xl lg:text-5xl">
            Your video idea, researched, written &{" "}
            <span className="text-gradient">produced end-to-end</span>
          </h1>
          <p className="mx-auto max-w-xl text-sm leading-relaxed text-pretty text-muted-foreground sm:text-base">
            Answer six questions and CreatorOS researches your niche, verifies claims, writes the
            script, generates narration &amp; footage, edits the video, designs the thumbnail and
            checks the quality — before you even lift a finger.
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-3">
          <Button asChild size="lg" className="group rounded-xl bg-gradient-to-r from-emerald-500 via-teal-500 to-sky-500 shadow-lg shadow-emerald-600/25 hover:shadow-emerald-500/40 hover:brightness-110">
            <Link href="/new">
              Create a project
              <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
            </Link>
          </Button>
          <Button asChild size="lg" variant="secondary" className="rounded-xl border-white/10 bg-white/5 hover:bg-white/10">
            <Link href="/settings">Manage API keys</Link>
          </Button>
        </div>

        {/* pipeline strip */}
        <div className="no-scrollbar mx-auto mt-8 flex max-w-4xl items-center gap-x-1.5 gap-y-2 overflow-x-auto pb-2 md:flex-wrap md:justify-center md:overflow-visible">
          {AGENT_ORDER.map((name, i) => (
            <span key={name} className="flex shrink-0 items-center gap-1.5">
              <span
                className="whitespace-nowrap rounded-full border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[0.7rem] font-medium text-muted-foreground backdrop-blur transition-colors hover:text-white"
                style={{ animationDelay: `${i * 0.15}s` }}
              >
                <span
                  className="mr-1.5 inline-block size-1.5 rounded-full align-middle"
                  style={{ background: AGENT_ACCENTS[name], boxShadow: `0 0 6px ${AGENT_ACCENTS[name]}` }}
                />
                {AGENT_META[name].role}
              </span>
              {i < AGENT_ORDER.length - 1 && (
                <ArrowRight className="size-3 animate-chip-flow text-muted-foreground/40" />
              )}
            </span>
          ))}
        </div>
      </section>

      {error && (
        <Card className="border-red-500/30 bg-red-500/[0.06]">
          <CardContent className="pt-6">
            <p className="text-sm text-red-300">
              Could not reach the backend at <code className="font-mono">localhost:8000</code>.{" "}
              Is it running? Start it with <code className="font-mono">docker compose up -d</code>.
            </p>
          </CardContent>
        </Card>
      )}

      {/* ------------------------------------------------ projects */}
      <section className="space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="font-heading text-xl font-semibold tracking-tight sm:text-2xl">Projects</h2>
            <p className="text-sm text-muted-foreground">
              {projects.length === 0
                ? "Your production studio is empty — start something."
                : `${projects.length} project${projects.length === 1 ? "" : "s"} in your studio.`}
            </p>
          </div>
          <Button asChild variant="outline" className="rounded-xl">
            <Link href="/new">
              <Plus />
              New project
            </Link>
          </Button>
        </div>

        {!error && projects.length === 0 ? (
          <Card className="border-dashed border-white/15 bg-white/[0.02]">
            <CardHeader className="items-center pb-2 text-center">
              <div className="mb-2 flex size-12 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-500/30 via-teal-500/20 to-sky-500/30 ring-1 ring-white/10">
                <Video className="size-6 text-emerald-300" />
              </div>
              <CardTitle>No projects yet</CardTitle>
              <CardDescription className="max-w-md">
                Answer six questions and the whole pipeline runs: trend → planner → research →
                competitor → script → SEO → voice → video → TTS → footage → render → thumbnail →
                quality → upload.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex justify-center pb-6">
              <Button
                asChild
                className="rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 shadow-lg shadow-emerald-600/25 hover:shadow-emerald-500/40 hover:brightness-110"
              >
                <Link href="/new">
                  <Sparkles />
                  Create your first project
                </Link>
              </Button>
            </CardContent>
          </Card>
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {projects.map((project, i) => (
              <Link
                key={project.id}
                href={`/projects/${project.id}`}
                className="card-hover group relative overflow-hidden rounded-2xl border border-white/10 bg-card/60 backdrop-blur hover:border-emerald-400/25"
              >
                <div
                  className={`pointer-events-none absolute inset-0 bg-gradient-to-br opacity-0 transition-opacity duration-300 group-hover:opacity-100 ${CARD_GRADIENTS[i % CARD_GRADIENTS.length]}`}
                />
                <div className="relative p-5">
                  <div className="flex items-start justify-between gap-2">
                    <CardTitle className="font-heading text-base leading-snug group-hover:text-white">
                      {project.name}
                    </CardTitle>
                    <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg bg-white/5 ring-1 ring-white/10 transition-all group-hover:bg-gradient-to-br group-hover:from-emerald-500 group-hover:to-teal-500">
                      <ArrowRight className="size-3.5 text-muted-foreground transition-all group-hover:translate-x-0.5 group-hover:text-white" />
                    </span>
                  </div>
                  <CardDescription className="mt-1 line-clamp-2">{project.niche}</CardDescription>
                  <div className="mt-4 flex flex-wrap items-center gap-1.5 text-xs">
                    <Badge variant="outline" className="border-white/10 bg-white/[0.04] text-muted-foreground">
                      {project.style}
                    </Badge>
                    <Badge variant="outline" className="border-white/10 bg-white/[0.04] text-muted-foreground">
                      {project.length_minutes} min
                    </Badge>
                    <Badge variant="outline" className="border-white/10 bg-white/[0.04] text-muted-foreground">
                      {project.language}
                    </Badge>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>

      <p className="flex items-center justify-center gap-1.5 text-xs text-muted-foreground/80">
        <CalendarClock className="size-3.5" />
        Mock mode is on by default — add GEMINI_API_KEY to .env for real AI agents. Free path:
        Gemini free tier + Pexels + edge-tts.
      </p>
    </div>
  );
}