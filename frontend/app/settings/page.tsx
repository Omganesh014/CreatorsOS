"use client";

import Link from "next/link";
import { useEffect, useSyncExternalStore, useState } from "react";
import { ArrowLeft, Copy, KeyRound, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ReadinessPanel } from "@/components/readiness-panel";
import { useAuth } from "@/lib/auth";

import {
  createApiKey,
  getApiKey,
  listApiKeys,
  removeApiKey,
  revokeApiKey,
  setApiKey,
  subscribeApiKey,
} from "@/lib/api";
import type { ApiKey } from "@/lib/types";

export default function SettingsPage() {
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [name, setName] = useState("");
  const [revealedKey, setRevealedKey] = useState<string | null>(null);
  const [savedKey, setSavedKey] = useState("");
  const [busy, setBusy] = useState(false);
  const stored = useSyncExternalStore(subscribeApiKey, getApiKey, () => null);
  const { user: signedInUser, signIn } = useAuth();

  const loadKeys = async () => {
    try {
      setKeys(await listApiKeys());
    } catch {
      // if no key exists yet, listing works in bootstrap mode; otherwise the
      // settings page just shows the creation card and the 401 is surfaced
      // on create
    }
  };

  useEffect(() => {
    let ignore = false;
    listApiKeys()
      .then((rows) => {
        if (!ignore) setKeys(rows);
      })
      .catch(() => {});
    return () => {
      ignore = true;
    };
  }, []);

  const create = async () => {
    setBusy(true);
    try {
      const created = await createApiKey(name || "default");
      setApiKey(created.raw_key);
      setRevealedKey(created.raw_key);
      setName("");
      await loadKeys();
      toast.success("Key created — copy it now, it is shown only once");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const saveExisting = () => {
    const key = savedKey.trim();
    if (!key) return;
    setApiKey(key);
    setSavedKey("");
    toast.success("Key saved for this browser");
  };

  const revoke = async (key: ApiKey) => {
    if (!confirm(`Revoke key "${key.name}" (${key.prefix})? This cannot be undone.`)) return;
    try {
      await revokeApiKey(key.id);
      if (stored && key.prefix === stored.slice(0, 14)) {
        removeApiKey();
      }
      await loadKeys();
      toast.success("Key revoked");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6">
      <div className="flex items-center gap-3">
        <Button asChild variant="ghost" size="icon" className="-ml-1 text-muted-foreground">
          <Link href="/" aria-label="Back to dashboard">
            <ArrowLeft />
          </Link>
        </Button>
        <div>
          <h1 className="text-gradient font-heading text-2xl font-bold leading-tight">API keys</h1>
          <p className="text-sm text-muted-foreground">
            Hashed keys authenticate API and automation calls (ADR-0002).
          </p>
        </div>
      </div>

      <ReadinessPanel />

      <Card className="rounded-2xl border-white/10 bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Account</CardTitle>
          <CardDescription>
            {signedInUser
              ? "You are signed in with a secure browser session — projects you create belong to your account."
              : "Not signed in. Sign in to own your projects; API keys remain available for automations."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {signedInUser ? (
            <div className="flex items-center gap-3">
              {signedInUser.avatar_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={signedInUser.avatar_url}
                  alt=""
                  referrerPolicy="no-referrer"
                  className="size-9 rounded-full ring-1 ring-white/20"
                />
              )}
              <div className="min-w-0 text-sm">
                <p className="font-medium">{signedInUser.name ?? signedInUser.email}</p>
                <p className="text-xs text-muted-foreground">{signedInUser.email}</p>
              </div>
              {signedInUser.is_admin && (
                <Badge className="ml-auto bg-emerald-400/15 text-emerald-300 hover:bg-emerald-400/25">
                  admin
                </Badge>
              )}
            </div>
          ) : (
            <Button
              onClick={() => signIn("/settings")}
              variant="secondary"
              className="border-white/10 bg-white/5 hover:bg-white/10"
            >
              Sign in with Google
            </Button>
          )}
        </CardContent>
      </Card>

      <Card className="rounded-2xl border-white/10 bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <KeyRound className="size-4" /> Create a key
          </CardTitle>
          <CardDescription>
            The first key can be created without credentials (bootstrap). Once a key exists,
            creating or revoking keys requires an existing key.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="key-name">Name</Label>
            <Input
              id="key-name"
              placeholder="e.g. my-automation"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <Button onClick={create} disabled={busy}>
            <Plus />
            Create key
          </Button>
          {revealedKey && (
            <div className="flex items-center gap-2 rounded-lg border border-amber-400/40 bg-amber-500/10 p-3">
              <code className="min-w-0 flex-1 break-all font-mono text-xs">{revealedKey}</code>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Copy key"
                onClick={() => {
                  navigator.clipboard.writeText(revealedKey);
                  toast.success("Copied to clipboard");
                }}
              >
                <Copy />
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      <Card className="rounded-2xl border-white/10 bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <KeyRound className="size-4" /> Use an existing key
          </CardTitle>
          <CardDescription>
            Already have a key (e.g. set via <code>BOOTSTRAP_API_KEY</code>)?
            Save it to this browser here — no key creation needed.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="existing-key">API key</Label>
            <Input
              id="existing-key"
              placeholder="cos_..."
              value={savedKey}
              onChange={(e) => setSavedKey(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") saveExisting();
              }}
            />
          </div>
          <Button onClick={saveExisting} disabled={!savedKey.trim()}>
            Save key
          </Button>
        </CardContent>
      </Card>

      <Card className="rounded-2xl border-white/10 bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Active keys</CardTitle>
          <CardDescription>
            {stored
              ? "Your browser is authenticated with a stored key."
              : "No key stored in this browser — mutations will be rejected."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {keys.length === 0 && (
            <p className="text-sm text-muted-foreground">No keys yet.</p>
          )}
          {keys.map((key) => (
            <div
              key={key.id}
              className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2.5 transition-colors hover:border-white/20"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <p className="truncate text-sm font-medium">{key.name}</p>
                  <Badge variant="outline" className="font-mono">
                    {key.prefix}
                  </Badge>
                  {key.revoked_at && <Badge variant="destructive">revoked</Badge>}
                </div>
                <p className="text-xs text-muted-foreground">
                  created {new Date(key.created_at).toLocaleString()}
                  {key.last_used_at
                    ? ` · last used ${new Date(key.last_used_at).toLocaleString()}`
                    : " · never used"}
                </p>
              </div>
              <Button variant="ghost" size="icon" aria-label={`Revoke ${key.name}`} onClick={() => revoke(key)}>
                <Trash2 />
              </Button>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
