"use client";

import { ArrowLeft, Pencil, Search, Users } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { DefinitionList, PageHeader, StatCard } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/controls";
import { Input, Label } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { memberTone, STATUS_LABEL } from "@/features/members/api";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate, formatDateTime } from "@/lib/format";

import { AiDraftsCard } from "@/features/ai/ai-drafts-card";
import { MemberNutritionCard } from "@/features/nutrition/member-nutrition-card";
import { ProgressPanel } from "@/features/nutrition/progress-panel";
import { MemberWorkoutsCard } from "@/features/workouts/member-workouts-card";

import { isoDay, useAddTrainerNote, useMyClient, useMyClients, useSessions, useTrainer, useTrainerDashboard, type Client } from "./api";
import { BookSessionButton, SessionList } from "./sessions";
import { ProfileDialog } from "./trainers-view";

function ClientRow({ c }: { c: Client }) {
  return (
    <li>
      <Link href={`/trainer/members/${c.member_id}`} className="flex items-center justify-between gap-3 rounded-md border border-border p-3 text-sm hover:border-lime-strong/50">
        <span className="min-w-0">
          <span className="block truncate font-medium">{c.full_name}</span>
          <span className="text-xs text-text-muted">
            {c.member_code} · {c.role}
            {c.current_term && ` · ${c.current_term.plan_name} until ${formatDate(c.current_term.end_date)}`}
          </span>
        </span>
        <Badge tone={memberTone(c.status)}>{STATUS_LABEL[c.status]}</Badge>
      </Link>
    </li>
  );
}

export function TrainerToday() {
  const { me } = useAuth();
  const { data, error, isPending, refetch } = useTrainerDashboard();
  const clients = useMyClients();
  if (isPending) return <Skeleton className="h-96" />;
  if (error) return <ErrorState error={error} title="Couldn't load your day" onRetry={() => void refetch()} />;
  const todayKey = data.today;
  const todays = data.sessions.filter((s) => isoDay(new Date(s.starts_at)) === todayKey);
  const later = data.sessions.filter((s) => isoDay(new Date(s.starts_at)) !== todayKey);
  return (
    <div className="space-y-6">
      <PageHeader title={`Today${me ? `, ${me.user.full_name.split(" ")[0]}` : ""}`} description={formatDate(data.today)} />
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="My clients" value={data.total_clients} hint={`${data.primary_clients} as primary trainer`} />
        <StatCard label="Sessions today" value={todays.filter((s) => s.status === "scheduled").length} />
        <StatCard label="Memberships ending this week" value={data.ending_soon.length} hint="Nudge them to renew" />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex-row items-start justify-between">
            <CardTitle>Today&apos;s sessions</CardTitle>
            <BookSessionButton members={(clients.data ?? []).map((c) => ({ id: c.member_id, name: c.full_name }))} />
          </CardHeader>
          <CardContent>
            <SessionList sessions={todays} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Ending soon</CardTitle>
            <CardDescription>Your clients whose membership ends within 7 days.</CardDescription>
          </CardHeader>
          <CardContent>
            {data.ending_soon.length === 0 ? (
              <p className="text-sm text-text-muted">Nobody this week.</p>
            ) : (
              <ul className="space-y-2">
                {data.ending_soon.map((c) => (
                  <ClientRow key={c.assignment_id} c={c} />
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Later this week</CardTitle>
        </CardHeader>
        <CardContent>
          <SessionList sessions={later} />
        </CardContent>
      </Card>
    </div>
  );
}

export function MyMembers() {
  const { data, error, isPending, refetch } = useMyClients();
  const [q, setQ] = useState("");
  const filtered = useMemo(
    () => (data ?? []).filter((c) => !q.trim() || `${c.full_name} ${c.member_code} ${c.phone ?? ""}`.toLowerCase().includes(q.trim().toLowerCase())),
    [data, q],
  );
  return (
    <div className="space-y-5">
      <PageHeader title="My members" description="Members assigned to you. Ask the front desk to change assignments." />
      <div className="relative max-w-md">
        <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
        <Input type="search" aria-label="Search my members" placeholder="Search" className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {isPending ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load your members" onRetry={() => void refetch()} />
      ) : filtered.length === 0 ? (
        <EmptyState icon={Users} title={q ? "No one matches" : "No members assigned yet"} description="Members appear here when the gym assigns them to you." />
      ) : (
        <ul className="grid gap-2 md:grid-cols-2">
          {filtered.map((c) => (
            <ClientRow key={c.assignment_id} c={c} />
          ))}
        </ul>
      )}
    </div>
  );
}

export function MyMember({ memberId }: { memberId: string }) {
  const { data: m, error, isPending, refetch } = useMyClient(memberId);
  const addNote = useAddTrainerNote(memberId);
  const [note, setNote] = useState("");
  if (isPending) return <Skeleton className="h-96" />;
  if (error) return <ErrorState error={error} title="Couldn't load this member" onRetry={() => void refetch()} />;
  const ec = m.emergency_contact;
  return (
    <div className="space-y-6">
      <Link href="/trainer/members" className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> My members
      </Link>
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-bold">{m.full_name}</h1>
        <Badge tone={memberTone(m.status)}>{STATUS_LABEL[m.status]}</Badge>
        <Badge tone="neutral">You&apos;re {m.my_role}</Badge>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Details</CardTitle>
          </CardHeader>
          <CardContent>
            <DefinitionList
              items={[
                ["Member code", m.member_code],
                ["Phone", m.phone],
                ["Date of birth", m.date_of_birth ? formatDate(m.date_of_birth) : null],
                ["Sex", m.sex],
                ["Membership", m.current_term ? `${m.current_term.plan_name} until ${formatDate(m.current_term.end_date)}` : "None"],
                ["Trainers", m.trainers.join(", ")],
                ["Emergency contact", ec ? `${ec.name} · ${ec.phone}` : null],
              ]}
            />
            <p className="mt-4 text-xs text-text-muted">Nutrition plans, body metrics and progress arrive in Phase 9.</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex-row items-start justify-between">
            <CardTitle>Upcoming sessions</CardTitle>
            <BookSessionButton members={[{ id: m.id, name: m.full_name }]} defaultMemberId={m.id} />
          </CardHeader>
          <CardContent>
            <SessionList sessions={m.upcoming_sessions} showMember={false} />
          </CardContent>
        </Card>
      </div>
      <MemberWorkoutsCard memberId={m.id} memberName={m.full_name.split(" ")[0] ?? m.full_name} basePath="/trainer/workouts" />
      <MemberNutritionCard memberId={m.id} memberName={m.full_name.split(" ")[0] ?? m.full_name} basePath="/trainer/nutrition" />
      <AiDraftsCard memberId={m.id} workoutsPath="/trainer/workouts" nutritionPath="/trainer/nutrition" />
      <ProgressPanel memberId={m.id} canRecord canSetTargets canCalculate />
      <Card>
        <CardHeader>
          <CardTitle>Coaching notes</CardTitle>
          <CardDescription>Shared with the gym&apos;s staff and the member&apos;s other trainers. Never shown to the member.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <form
            className="space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (note.trim()) addNote.mutate(note.trim(), { onSuccess: () => setNote("") });
            }}
          >
            <Textarea aria-label="New coaching note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} className="min-h-16" />
            {addNote.error && <Alert tone="danger">{addNote.error instanceof ApiError ? addNote.error.detail : "Couldn't save the note."}</Alert>}
            <div className="flex justify-end">
              <Button size="sm" type="submit" disabled={addNote.isPending || !note.trim()}>
                Add note
              </Button>
            </div>
          </form>
          {m.notes.length === 0 ? (
            <p className="text-sm text-text-muted">No notes yet.</p>
          ) : (
            <ul className="space-y-3">
              {m.notes.map((n) => (
                <li key={n.id} className="text-sm">
                  <p className="whitespace-pre-wrap">{n.body}</p>
                  <p className="text-xs text-text-muted">
                    {n.author_name ?? "You"} · {formatDateTime(n.created_at)}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function MySchedule() {
  const [from, setFrom] = useState(() => isoDay(new Date()));
  const [days, setDays] = useState(14);
  const to = isoDay(new Date(new Date(`${from}T12:00:00`).getTime() + (days - 1) * 86_400_000));
  const sessions = useSessions({ from, to });
  const clients = useMyClients();
  return (
    <div className="space-y-5">
      <PageHeader
        title="Schedule"
        description="Your personal training sessions."
        actions={<BookSessionButton members={(clients.data ?? []).map((c) => ({ id: c.member_id, name: c.full_name }))} />}
      />
      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-1.5">
          <Label htmlFor="sched-from">From</Label>
          <Input id="sched-from" type="date" className="w-40" value={from} onChange={(e) => e.target.value && setFrom(e.target.value)} />
        </div>
        <div className="flex gap-1">
          {[7, 14, 30].map((d) => (
            <Button key={d} size="sm" variant={d === days ? "primary" : "secondary"} onClick={() => setDays(d)}>
              {d} days
            </Button>
          ))}
        </div>
      </div>
      {sessions.isPending ? (
        <Skeleton className="h-64" />
      ) : sessions.error ? (
        <ErrorState error={sessions.error} title="Couldn't load your schedule" onRetry={() => void sessions.refetch()} />
      ) : (
        <SessionList sessions={sessions.data} />
      )}
    </div>
  );
}

export function MyTrainerProfile() {
  const { me } = useAuth();
  const id = me?.gym?.gym_user_id ?? "";
  const { data, error, isPending, refetch } = useTrainer(id);
  const [editing, setEditing] = useState(false);
  if (!id || isPending) return <Skeleton className="h-64" />;
  if (error) return <ErrorState error={error} title="Couldn't load your profile" onRetry={() => void refetch()} />;
  return (
    <div className="space-y-5">
      <PageHeader
        title="My profile"
        actions={
          <Button variant="secondary" onClick={() => setEditing(true)}>
            <Pencil aria-hidden /> Edit
          </Button>
        }
      />
      <Card>
        <CardContent className="space-y-3 pt-5 text-sm">
          <p className={data.bio ? "" : "text-text-muted"}>{data.bio ?? "Add a short bio so the gym can introduce you to members."}</p>
          <DefinitionList
            items={[
              ["Specialisations", data.specializations.join(", ") || null],
              ["Certifications", data.certifications.map((c) => c.name).join(", ") || null],
              ["New clients", data.accepting_clients ? "Accepting" : "Not accepting"],
              ["Clients", `${data.primary_clients} primary · ${data.secondary_clients} secondary`],
            ]}
          />
        </CardContent>
      </Card>
      <ProfileDialog open={editing} onClose={() => setEditing(false)} trainer={data} />
    </div>
  );
}
