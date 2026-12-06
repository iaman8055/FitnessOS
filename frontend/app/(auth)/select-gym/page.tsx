"use client";

import { Building2, ChevronRight, LayoutDashboard, LogOut } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AuthCard } from "@/features/auth/auth-card";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { homeFor } from "@/lib/auth/routing";

const KIND_LABEL: Record<string, string> = { owner: "Owner", staff: "Staff", trainer: "Trainer", member: "Member" };
const BLOCKED = new Set(["suspended", "closed"]);

export default function SelectGymPage() {
  const { status, me, switchTenant, logout } = useAuth();
  const router = useRouter();
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (status === "anonymous") router.replace("/login?next=/select-gym");
  }, [status, router]);

  if (status !== "authenticated" || !me) {
    return (
      <AuthCard title="Choose a gym">
        <div aria-busy="true" className="space-y-2">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-16 w-full" />
          ))}
        </div>
      </AuthCard>
    );
  }

  async function choose(gymId: string | null) {
    setError("");
    setPending(gymId ?? "platform");
    try {
      const next = await switchTenant(gymId);
      router.replace(homeFor(next));
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Couldn't open that gym. Try again.");
      setPending(null);
    }
  }

  return (
    <AuthCard title="Choose a gym" description={`Signed in as ${me.user.full_name}. You can switch any time from the account menu.`}>
      {error && <Alert tone="danger">{error}</Alert>}
      {me.memberships.length === 0 && !me.user.is_platform_admin ? (
        <Alert tone="info">Your account isn&apos;t linked to an active gym yet. Ask your gym for an invitation.</Alert>
      ) : (
        <ul className="space-y-2">
          {me.user.is_platform_admin && (
            <li>
              <GymButton
                icon={LayoutDashboard}
                title="Platform console"
                subtitle="Platform administration"
                current={me.scope === "platform"}
                busy={pending === "platform"}
                onClick={() => void choose(null)}
              />
            </li>
          )}
          {me.memberships.map((m) => (
            <li key={m.gym_id}>
              <GymButton
                icon={Building2}
                title={m.gym_name}
                subtitle={KIND_LABEL[m.kind] ?? m.kind}
                badge={BLOCKED.has(m.gym_status) ? m.gym_status : undefined}
                current={me.gym?.id === m.gym_id}
                busy={pending === m.gym_id}
                onClick={() => void choose(m.gym_id)}
              />
            </li>
          ))}
        </ul>
      )}
      <Button variant="ghost" className="w-full" onClick={() => void logout().then(() => router.replace("/login"))}>
        <LogOut aria-hidden /> Sign out
      </Button>
    </AuthCard>
  );
}

function GymButton(props: {
  icon: typeof Building2;
  title: string;
  subtitle: string;
  badge?: string;
  current: boolean;
  busy: boolean;
  onClick: () => void;
}) {
  const Icon = props.icon;
  return (
    <button
      type="button"
      onClick={props.onClick}
      disabled={props.busy}
      aria-current={props.current ? "true" : undefined}
      className="flex w-full items-center gap-3 rounded-lg border border-border bg-surface p-4 text-left transition-colors hover:border-lime/60 disabled:opacity-60 aria-[current=true]:border-lime"
    >
      <span className="flex size-10 shrink-0 items-center justify-center rounded-md bg-surface-muted text-accent-text">
        <Icon aria-hidden className="size-5" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-semibold">{props.title}</span>
        <span className="block text-sm text-text-muted">{props.busy ? "Opening…" : props.subtitle}</span>
      </span>
      {props.badge && <Badge tone="danger">{props.badge}</Badge>}
      <ChevronRight aria-hidden className="size-4 text-text-muted" />
    </button>
  );
}
