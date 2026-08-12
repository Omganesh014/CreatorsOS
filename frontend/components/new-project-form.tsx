"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import { useState } from "react";
import { ArrowLeft, Sparkles } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

import { createProject } from "@/lib/api";
import {
  LANGUAGE_OPTIONS,
  LENGTH_OPTIONS,
  STYLES,
  type ContentStyle,
  type ProjectConfig,
} from "@/lib/types";

const DEFAULT_CONFIG: ProjectConfig = {
  name: "",
  niche: "",
  length_minutes: 8,
  style: "educational",
  audience: "",
  language: "English",
  upload_time: "09:00",
};

function Field({
  number,
  label,
  hint,
  children,
}: {
  number: string;
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <Label className="flex items-center gap-2">
        <span className="flex size-5 items-center justify-center rounded-md bg-gradient-to-br from-emerald-500 to-teal-600 font-mono text-[0.65rem] font-bold text-white shadow-sm shadow-emerald-500/30">
          {number}
        </span>
        {label}
      </Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function NewProjectForm() {
  const router = useRouter();
  const [config, setConfig] = useState<ProjectConfig>(DEFAULT_CONFIG);
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof ProjectConfig>(key: K, value: ProjectConfig[K]) =>
    setConfig((prev) => ({ ...prev, [key]: value }));

  const submit = async () => {
    const trimmed = {
      ...config,
      name: config.name.trim(),
      niche: config.niche.trim(),
      audience: config.audience.trim(),
    };
    if (!trimmed.name || !trimmed.niche || !trimmed.audience) {
      toast.error("Please fill in name, niche and audience");
      return;
    }
    setSaving(true);
    try {
      const project = await createProject(trimmed);
      toast.success("Project created");
      router.push(`/projects/${project.id}`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-2xl space-y-8">
      <div className="flex items-center gap-3">
        <Button asChild variant="ghost" size="icon" className="-ml-1 text-muted-foreground">
          <Link href="/" aria-label="Back to dashboard">
            <ArrowLeft />
          </Link>
        </Button>
        <div>
          <h1 className="text-gradient font-heading text-2xl font-bold">New project</h1>
          <p className="text-sm text-muted-foreground">
            Answer six questions — fourteen agents will do the rest.
          </p>
        </div>
      </div>

      <div className="gradient-ring rounded-2xl">
        <Card className="rounded-2xl border-0 bg-card/70 backdrop-blur-xl">
          <CardHeader className="border-b border-white/5 pb-4">
            <CardTitle className="flex items-center gap-2">
              <Sparkles className="size-4 text-emerald-300" />
              Project configuration
            </CardTitle>
            <CardDescription>
              These answers shape every agent in the pipeline (trend → … → upload).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5 pt-5">
            <Field number="1" label="Project name">
              <Input
                value={config.name}
                onChange={(e) => set("name", e.target.value)}
                placeholder="e.g. AI Tools Weekly #12"
                maxLength={120}
              />
            </Field>

            <Field number="2" label="Niche" hint="Topic area — what is the channel about?">
              <Input
                value={config.niche}
                onChange={(e) => set("niche", e.target.value)}
                placeholder="e.g. AI tools for developers"
                maxLength={100}
              />
            </Field>

            <Field number="3" label="Target length">
              <Select
                value={String(config.length_minutes)}
                onValueChange={(v) => set("length_minutes", Number(v))}
              >
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {LENGTH_OPTIONS.map((m) => (
                    <SelectItem key={m} value={String(m)}>
                      {m} minutes
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>

            <Field number="4" label="Content style">
              <Select
                value={config.style}
                onValueChange={(v) => set("style", v as ContentStyle)}
              >
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {STYLES.map((s) => (
                    <SelectItem key={s} value={s}>
                      {s[0].toUpperCase() + s.slice(1)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>

            <Field number="5" label="Target audience">
              <Input
                value={config.audience}
                onChange={(e) => set("audience", e.target.value)}
                placeholder="e.g. beginner developers"
                maxLength={100}
              />
            </Field>

            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
              <Field number="6" label="Language">
                <Select value={config.language} onValueChange={(v) => set("language", v)}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {LANGUAGE_OPTIONS.map((lang) => (
                      <SelectItem key={lang} value={lang}>
                        {lang}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>

              <Field number="7" label="Upload time" hint="24h HH:MM, used for scheduling">
                <Input
                  type="time"
                  value={config.upload_time}
                  onChange={(e) => set("upload_time", e.target.value)}
                />
              </Field>
            </div>

            <Button
              onClick={submit}
              disabled={saving}
              size="lg"
              className="w-full rounded-xl bg-gradient-to-r from-emerald-500 via-teal-500 to-sky-500 shadow-lg shadow-emerald-600/25 hover:shadow-emerald-500/40 hover:brightness-110"
            >
              <Sparkles />
              {saving ? "Creating…" : "Create project"}
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}