"use client";

import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/controls";
import type { MemberDetail } from "@/features/members/api";
import { ApiError } from "@/lib/api/errors";
import { formatDate } from "@/lib/format";

import { useAssign, useEndAssignment, useTrainers } from "./api";

export function MemberTrainersCard({ member, canManage }: { member: MemberDetail; canManage: boolean }) {
  const trainers = useTrainers(false, canManage);
  const assign = useAssign();
  const end = useEndAssignment();
  const [trainerId, setTrainerId] = useState("");
  const [role, setRole] = useState<"primary" | "secondary">("primary");
  const error = assign.error ?? end.error;
  const available = trainers.data?.filter((t) => !member.trainers.some((m) => m.trainer_gym_user_id === t.gym_user_id)) ?? [];

  return (
    <Card>
      <CardHeader>
        <CardTitle>Trainers</CardTitle>
        <CardDescription>Assigned trainers see this member&apos;s profile and shared notes, never payments.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {error && <Alert tone="danger">{error instanceof ApiError ? error.detail : "Something went wrong."}</Alert>}
        {member.trainers.length === 0 ? (
          <p className="text-sm text-text-muted">No trainer assigned.</p>
        ) : (
          <ul className="divide-y divide-border">
            {member.trainers.map((t) => (
              <li key={t.assignment_id} className="flex items-center justify-between gap-2 py-2 text-sm">
                <span>
                  {t.trainer_name} <Badge tone={t.role === "primary" ? "accent" : "neutral"}>{t.role}</Badge>
                  <span className="block text-xs text-text-muted">since {formatDate(t.starts_on)}</span>
                </span>
                {canManage && (
                  <Button size="sm" variant="ghost" disabled={end.isPending} onClick={() => end.mutate({ id: t.assignment_id, reason: null })}>
                    Unassign
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        {canManage && available.length > 0 && (
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const chosen = trainerId || available[0]!.gym_user_id;
              assign.mutate({ trainerId: chosen, body: { member_id: member.id, role } }, { onSuccess: () => setTrainerId("") });
            }}
          >
            <Select aria-label="Trainer" className="min-w-40 flex-1" value={trainerId || available[0]!.gym_user_id} onChange={(e) => setTrainerId(e.target.value)}>
              {available.map((t) => (
                <option key={t.gym_user_id} value={t.gym_user_id}>
                  {t.full_name}
                  {!t.accepting_clients ? " (not taking clients)" : ""}
                </option>
              ))}
            </Select>
            <Select aria-label="Role" className="w-32" value={role} onChange={(e) => setRole(e.target.value as typeof role)}>
              <option value="primary">Primary</option>
              <option value="secondary">Secondary</option>
            </Select>
            <Button type="submit" size="sm" variant="secondary" disabled={assign.isPending}>
              Assign
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
