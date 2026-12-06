"use client";

import { ArrowLeft, Dumbbell, Pencil, UserPlus } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { PageHeader, StatCard, Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { memberTone, STATUS_LABEL, useMembers } from "@/features/members/api";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate } from "@/lib/format";

import { isoDay, useAssign, useEndAssignment, useSessions, useTrainer, useTrainers, useUpdateTrainer, type Trainer, type TrainerDetail } from "./api";
import { BookSessionButton, SessionList } from "./sessions";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail : "Something went wrong. Try again.");

export function TrainersList() {
  const { data, error, isPending, refetch } = useTrainers();
  return (
    <div className="space-y-5">
      <PageHeader
        title="Trainers"
        description="Coaches, their clients and their PT schedule. Invite new trainers from Staff & roles."
        actions={
          <Button variant="secondary" asChild>
            <Link href="/gym/staff">
              <UserPlus aria-hidden /> Invite a trainer
            </Link>
          </Button>
        }
      />
      {isPending ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-40" />
          ))}
        </div>
      ) : error ? (
        <ErrorState error={error} title="Couldn't load trainers" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState icon={Dumbbell} title="No trainers yet" description="Invite trainers from Staff & roles; they appear here once they accept." />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((t) => (
            <Link key={t.gym_user_id} href={`/gym/trainers/${t.gym_user_id}`} className="group">
              <Card className="h-full transition-colors group-hover:border-lime-strong/50">
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle>{t.full_name}</CardTitle>
                    {!t.accepting_clients && <Badge tone="neutral">Not taking clients</Badge>}
                  </div>
                  <CardDescription>{t.specializations.join(" · ") || "No specialisations listed"}</CardDescription>
                </CardHeader>
                <CardContent className="text-sm text-text-muted">
                  {t.primary_clients} primary client{t.primary_clients === 1 ? "" : "s"}
                  {t.secondary_clients > 0 && ` · ${t.secondary_clients} secondary`} · {t.sessions_next_7_days} session
                  {t.sessions_next_7_days === 1 ? "" : "s"} this week
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

export function TrainerDetailView({ trainerId }: { trainerId: string }) {
  const { me } = useAuth();
  const canManage = me?.permissions.includes("trainers.manage") ?? false;
  const { data: t, error, isPending, refetch } = useTrainer(trainerId);
  const today = new Date();
  const week = new Date(today.getTime() + 13 * 86_400_000);
  const sessions = useSessions({ from: isoDay(today), to: isoDay(week), trainerId });
  const endAssignment = useEndAssignment();
  const [editing, setEditing] = useState(false);
  const [assigning, setAssigning] = useState(false);

  if (isPending) return <Skeleton className="h-96" />;
  if (error) return <ErrorState error={error} title="Couldn't load this trainer" onRetry={() => void refetch()} />;

  return (
    <div className="space-y-6">
      <Link href="/gym/trainers" className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Trainers
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">{t.full_name}</h1>
          <p className="text-sm text-text-muted">{[t.email, t.phone].filter(Boolean).join(" · ")}</p>
        </div>
        {canManage && (
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => setEditing(true)}>
              <Pencil aria-hidden /> Edit profile
            </Button>
            <Button onClick={() => setAssigning(true)}>
              <UserPlus aria-hidden /> Assign member
            </Button>
          </div>
        )}
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="Primary clients" value={t.primary_clients} />
        <StatCard label="Secondary clients" value={t.secondary_clients} />
        <StatCard label="Sessions next 7 days" value={t.sessions_next_7_days} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Profile</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <p className={t.bio ? "" : "text-text-muted"}>{t.bio ?? "No bio yet."}</p>
            {t.specializations.length > 0 && (
              <ul className="flex flex-wrap gap-1">
                {t.specializations.map((s) => (
                  <li key={s}>
                    <Badge tone="neutral">{s}</Badge>
                  </li>
                ))}
              </ul>
            )}
            {t.certifications.length > 0 && (
              <ul className="space-y-1">
                {t.certifications.map((c, i) => (
                  <li key={i}>
                    {c.name}
                    <span className="text-text-muted">{[c.issuer, c.year].filter(Boolean).length ? ` · ${[c.issuer, c.year].filter(Boolean).join(", ")}` : ""}</span>
                  </li>
                ))}
              </ul>
            )}
            <p className="text-text-muted">{t.accepting_clients ? "Accepting new clients" : "Not taking new clients"}</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex-row items-start justify-between">
            <CardTitle>PT schedule (2 weeks)</CardTitle>
            {canManage && (
              <BookSessionButton
                members={t.clients.map((c) => ({ id: c.member_id, name: c.full_name }))}
                trainers={[{ id: t.gym_user_id, name: t.full_name }]}
                defaultTrainerId={t.gym_user_id}
              />
            )}
          </CardHeader>
          <CardContent>{sessions.isPending ? <Skeleton className="h-24" /> : <SessionList sessions={sessions.data ?? []} canUpdate={canManage} />}</CardContent>
        </Card>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Clients</CardTitle>
        </CardHeader>
        <CardContent>
          {endAssignment.error && <Alert tone="danger">{errorText(endAssignment.error)}</Alert>}
          {t.clients.length === 0 ? (
            <p className="text-sm text-text-muted">No clients assigned.</p>
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Member</Th>
                  <Th>Role</Th>
                  <Th>Since</Th>
                  <Th>Membership</Th>
                  {canManage && <Th className="sr-only">Actions</Th>}
                </tr>
              </thead>
              <tbody>
                {t.clients.map((c) => (
                  <tr key={c.assignment_id}>
                    <Td>
                      <Link href={`/gym/members/${c.member_id}`} className="font-medium hover:underline">
                        {c.full_name}
                      </Link>
                      <p className="text-xs text-text-muted">{c.member_code}</p>
                    </Td>
                    <Td className="capitalize">{c.role}</Td>
                    <Td>{formatDate(c.since)}</Td>
                    <Td>
                      <Badge tone={memberTone(c.status)}>{STATUS_LABEL[c.status]}</Badge>
                      {c.current_term && <span className="ml-2 text-xs text-text-muted">until {formatDate(c.current_term.end_date)}</span>}
                    </Td>
                    {canManage && (
                      <Td className="text-right">
                        <Button size="sm" variant="ghost" disabled={endAssignment.isPending} onClick={() => endAssignment.mutate({ id: c.assignment_id, reason: null })}>
                          Unassign
                        </Button>
                      </Td>
                    )}
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </CardContent>
      </Card>
      <ProfileDialog open={editing} onClose={() => setEditing(false)} trainer={t} />
      <AssignMemberDialog open={assigning} onClose={() => setAssigning(false)} trainer={t} />
    </div>
  );
}

export function ProfileDialog({ open, onClose, trainer }: { open: boolean; onClose: () => void; trainer: Trainer }) {
  const update = useUpdateTrainer(trainer.gym_user_id);
  const [certs, setCerts] = useState(() => trainer.certifications.map((c) => `${c.name}${c.issuer ? `, ${c.issuer}` : ""}${c.year ? `, ${c.year}` : ""}`).join("\n"));
  return (
    <Dialog open={open} onClose={() => { update.reset(); onClose(); }} title="Trainer profile" description="Shown to staff now, and to members in a later phase.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          update.mutate(
            {
              bio: String(f.get("bio") ?? "").trim() || null,
              specializations: String(f.get("specializations") ?? "").split(",").map((s) => s.trim()).filter(Boolean),
              certifications: certs
                .split("\n")
                .map((line) => line.split(",").map((x) => x.trim()))
                .filter(([name]) => name)
                .map(([name, issuer, year]) => ({ name: name!, issuer: issuer || null, year: year && /^\d{4}$/.test(year) ? Number(year) : null })),
              accepting_clients: f.get("accepting") === "on",
            },
            { onSuccess: () => { update.reset(); onClose(); } },
          );
        }}
      >
        {update.error && <Alert tone="danger">{errorText(update.error)}</Alert>}
        <Field label="Bio">{(id) => <Textarea id={id} name="bio" maxLength={2000} defaultValue={trainer.bio ?? ""} />}</Field>
        <FormField label="Specialisations" name="specializations" hint="Comma separated, e.g. Strength, Yoga, Fat loss" defaultValue={trainer.specializations.join(", ")} />
        <Field label="Certifications" hint="One per line: name, issuer, year">
          {(id, d) => <Textarea id={id} aria-describedby={d} value={certs} onChange={(e) => setCerts(e.target.value)} className="min-h-20" />}
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" name="accepting" defaultChecked={trainer.accepting_clients} className="size-4 accent-lime-strong" />
          Accepting new clients
        </label>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={update.isPending}>
            {update.isPending ? "Saving…" : "Save"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function AssignMemberDialog({ open, onClose, trainer }: { open: boolean; onClose: () => void; trainer: TrainerDetail }) {
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim().length >= 2 ? search.trim() : "");
  const members = useMembers({ q, page: 1 });
  const assign = useAssign();
  const [role, setRole] = useState<"primary" | "secondary">("primary");
  const assigned = new Set(trainer.clients.map((c) => c.member_id));
  return (
    <Dialog open={open} onClose={() => { assign.reset(); onClose(); }} title={`Assign a member to ${trainer.full_name}`} description="Making someone's primary trainer replaces their current primary trainer.">
      <div className="space-y-4">
        {assign.error && <Alert tone="danger">{errorText(assign.error)}</Alert>}
        {assign.isSuccess && <Alert tone="success">Assigned.</Alert>}
        <div className="flex gap-2">
          <Input type="search" aria-label="Search members" placeholder="Search name, phone or code" value={search} onChange={(e) => setSearch(e.target.value)} />
          <Select aria-label="Role" className="w-36" value={role} onChange={(e) => setRole(e.target.value as typeof role)}>
            <option value="primary">Primary</option>
            <option value="secondary">Secondary</option>
          </Select>
        </div>
        {members.isPending ? (
          <Skeleton className="h-32" />
        ) : (
          <ul className="max-h-72 divide-y divide-border overflow-y-auto">
            {members.data?.items.map((m) => (
              <li key={m.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                <span>
                  {m.full_name} <span className="text-xs text-text-muted">· {m.member_code}</span>
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={assign.isPending || assigned.has(m.id)}
                  onClick={() => assign.mutate({ trainerId: trainer.gym_user_id, body: { member_id: m.id, role } })}
                >
                  {assigned.has(m.id) ? "Assigned" : "Assign"}
                </Button>
              </li>
            ))}
            {members.data?.items.length === 0 && <li className="py-2 text-sm text-text-muted">No members found.</li>}
          </ul>
        )}
      </div>
    </Dialog>
  );
}
