"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/controls";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate } from "@/lib/format";

import { errorText, useAssignNutrition, useEndNutritionAssignment, useNutritionAssignments, useNutritionPlans } from "./api";

/** Current nutrition plan and logging adherence for one member; assign or personalise a plan. */
export function MemberNutritionCard({ memberId, memberName, basePath }: { memberId: string; memberName: string; basePath: string }) {
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const assignments = useNutritionAssignments({ memberId });
  const ok = !assignments.error;
  const templates = useNutritionPlans({ kind: "template", status: "published" }, ok);
  const personal = useNutritionPlans({ kind: "member", memberId }, ok);
  const assign = useAssignNutrition();
  const end = useEndNutritionAssignment();
  const router = useRouter();
  const qc = useQueryClient();
  const [planId, setPlanId] = useState("");
  const personalise = useMutation({
    mutationFn: async (sourceId: string) =>
      unwrap(
        await api.POST("/api/v1/gym/nutrition-plans/{plan_id}/duplicate", {
          params: { path: { plan_id: sourceId } },
          body: { name: `${memberName}'s meal plan`, kind: "member", member_id: memberId },
        }),
      ),
    onSuccess: (p) => {
      void qc.invalidateQueries({ queryKey: ["gym", "nutrition"] });
      router.push(`${basePath}/${p.id}`);
    },
  });

  if (assignments.error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Nutrition</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-text-muted">{errorText(assignments.error)}</p>
        </CardContent>
      </Card>
    );
  }
  const active = assignments.data?.find((a) => !a.ended_at);
  const history = assignments.data?.filter((a) => a.ended_at) ?? [];
  const options = [
    ...(personal.data?.filter((p) => p.current_version_id) ?? []).map((p) => ({ id: p.id, label: `${p.name} (personal)` })),
    ...(templates.data ?? []).map((p) => ({ id: p.id, label: p.name })),
  ];
  const chosen = planId || options[0]?.id || "";
  const error = assign.error ?? end.error ?? personalise.error;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Nutrition</CardTitle>
        <CardDescription>The member logs meals in the app, choosing the plan or an approved alternative.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {error && <Alert tone="danger">{errorText(error)}</Alert>}
        {assignments.isPending ? (
          <Skeleton className="h-20" />
        ) : active ? (
          <div className="space-y-1 rounded-md border border-border p-3 text-sm">
            <div className="flex items-center justify-between gap-2">
              <Link href={`${basePath}/${active.plan_id}`} className="font-semibold hover:underline">
                {active.plan_name}
              </Link>
              <Badge tone="neutral">v{active.version_no}</Badge>
            </div>
            <p className="text-text-muted">Since {formatDate(active.starts_on)}</p>
            <p>
              Logged meals on <strong className="tabular">{active.days_logged_last_14}</strong> of the last 14 days
            </p>
            {can("nutrition.assign") && (
              <Button size="sm" variant="ghost" className="-ml-2" disabled={end.isPending} onClick={() => end.mutate({ id: active.id, reason: null })}>
                End plan
              </Button>
            )}
          </div>
        ) : (
          <p className="text-sm text-text-muted">No nutrition plan assigned.</p>
        )}

        {can("nutrition.assign") && options.length > 0 && (
          <div className="flex flex-wrap gap-2">
            <Select aria-label="Nutrition plan to assign" className="min-w-44 flex-1" value={chosen} onChange={(e) => setPlanId(e.target.value)}>
              {options.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.label}
                </option>
              ))}
            </Select>
            <Button size="sm" variant="secondary" disabled={assign.isPending || !chosen} onClick={() => assign.mutate({ plan_id: chosen, member_ids: [memberId] })}>
              {active ? "Switch plan" : "Assign"}
            </Button>
            {can("nutrition.manage") && (
              <Button size="sm" variant="ghost" disabled={personalise.isPending || !chosen} onClick={() => personalise.mutate(chosen)}>
                Personalise a copy
              </Button>
            )}
          </div>
        )}

        {history.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-text-muted">Previous plans ({history.length})</summary>
            <ul className="mt-2 space-y-1">
              {history.map((a) => (
                <li key={a.id} className="text-text-muted">
                  {a.plan_name} v{a.version_no} · {formatDate(a.starts_on)} – {a.ended_at ? formatDate(a.ended_at) : ""}
                  {a.end_reason && ` · ${a.end_reason}`}
                </li>
              ))}
            </ul>
          </details>
        )}
      </CardContent>
    </Card>
  );
}
