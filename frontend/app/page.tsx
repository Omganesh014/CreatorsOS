import Link from "next/link";
import { CalendarClock, Plus, Video } from "lucide-react";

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
import type { Project } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function DashboardPage() {
  let projects: Project[] = [];
  let error: string | null = null;
  try {
    const page = await listProjects();
    projects = page.items;
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Projects</h1>
          <p className="text-muted-foreground">
            Your YouTube content pipeline — ten agents per project.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button asChild variant="outline">
            <Link href="/settings">Settings</Link>
          </Button>
          <Button asChild>
            <Link href="/new">
              <Plus />
              New project
            </Link>
          </Button>
        </div>
      </div>

      {error && (
        <Card className="border-destructive/40 bg-destructive/5">
          <CardContent className="pt-6">
            <p className="text-sm text-destructive">
              Could not reach the backend at <code className="font-mono">localhost:8000</code>.{" "}
              Is it running? Start it with <code className="font-mono">docker compose up -d</code>.
            </p>
          </CardContent>
        </Card>
      )}

      {!error && projects.length === 0 && (
        <Card className="border-dashed">
          <CardHeader>
            <CardTitle>No projects yet</CardTitle>
            <CardDescription>
              Create your first project — answer six questions and ten agents run the whole
              pipeline: trend → research → competitor → script → SEO → voice → video → thumbnail →
              quality → upload.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button asChild variant="outline">
              <Link href="/new">
                <Plus />
                Create a project
              </Link>
            </Button>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {projects.map((project) => (
          <Link key={project.id} href={`/projects/${project.id}`} className="group">
            <Card className="h-full transition-colors group-hover:border-primary/50">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <CardTitle className="text-base leading-snug group-hover:text-primary">
                    {project.name}
                  </CardTitle>
                  <Video className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                </div>
                <CardDescription className="line-clamp-2">{project.niche}</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap items-center gap-1.5 text-xs">
                <Badge variant="outline">{project.style}</Badge>
                <Badge variant="outline">{project.length_minutes} min</Badge>
                <Badge variant="outline">{project.language}</Badge>
              </CardContent>
            </Card>
          </Link>
        ))}
      </div>

      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <CalendarClock className="size-3.5" />
        Mock mode is on by default — add GEMINI_API_KEY to .env for real AI agents.
      </p>
    </div>
  );
}