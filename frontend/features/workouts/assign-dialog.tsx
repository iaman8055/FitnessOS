"use client";

import { useDeferredValue, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useMembers } from "@/features/members/api";
import { useMyClients } from "@/features/trainers/api";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";

import { useAssignNutrition } from "../nutrition/api";
import { useAssignPlan, type WorkoutPlan } from "./api";

type AssignablePlan = Pick<WorkoutPlan, "id" | "name" | "kind" | "member_id" | "member_name">;

/** Staff pick from all members; trainers only from their own clients (the API enforces both). */
export function AssignPlanDialog({
  plan,
  open,
  onClose,
  target = "workouts",
}: {
  plan: AssignablePlan;
  open: boolean;
  onClose: () => void;
  target?: "workouts" | "nutrition";
}) {
  const { me } = useAuth();
  const staff = me?.permissions.includes("members.read") ?? false;
  const bulk = me?.permissions.includes("workouts.assign_bulk") ?? false;
  const [search, setSearch] = useState("");
  const q = useDeferredValue(search.trim().length >= 2 ? search.trim() : "");
  const members = useMembers({ q, page: 1 });
  const clients = useMyClients();
  const [selected, setSelected] = useState<string[]>([]);
  const workoutAssign = useAssignPlan();
  const nutritionAssign = useAssignNutrition();
  const assign = target === "nutrition" ? nutritionAssign : workoutAssign;

  const options = (
    staff
      ? (members.data?.items ?? []).map((m) => ({ id: m.id, name: m.full_name, hint: m.member_code }))
      : (clients.data ?? []).map((c) => ({ id: c.member_id, name: c.full_name, hint: c.member_code }))
  ).filter((o) => !q || staff || o.name.toLowerCase().includes(q.toLowerCase()));
  const personal = plan.kind === "member" && plan.member_id;

  const close = () => {
    assign.reset();
    setSelected([]);
    onClose();
  };
  const toggle = (id: string) =>
    setSelected((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : bulk ? [...cur, id] : [id]));

  return (
    <Dialog open={open} onClose={close} title={`Assign “${plan.name}”`} description="Members follow the current published version. Their previous plan ends today; its history is kept.">
      {assign.isSuccess ? (
        <div className="space-y-4">
          <Alert tone="success">
            Assigned to {assign.data.assigned} member(s){assign.data.replaced ? `; ${assign.data.replaced} previous plan(s) ended` : ""}.
          </Alert>
          <div className="flex justify-end">
            <Button onClick={close}>Done</Button>
          </div>
        </div>
      ) : personal ? (
        <div className="space-y-4">
          {assign.error && <Alert tone="danger">{assign.error instanceof ApiError ? assign.error.detail : "Couldn't assign."}</Alert>}
          <p className="text-sm">This is {plan.member_name}&apos;s personal plan.</p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button disabled={assign.isPending} onClick={() => assign.mutate({ plan_id: plan.id, member_ids: [plan.member_id!] })}>
              Assign to {plan.member_name}
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          {assign.error && <Alert tone="danger">{assign.error instanceof ApiError ? assign.error.detail : "Couldn't assign."}</Alert>}
          <Input type="search" aria-label="Search members" placeholder={staff ? "Search name, phone or code" : "Filter your clients"} value={search} onChange={(e) => setSearch(e.target.value)} />
          {(staff ? members.isPending : clients.isPending) ? (
            <Skeleton className="h-40" />
          ) : (
            <ul className="max-h-72 divide-y divide-border overflow-y-auto">
              {options.map((o) => (
                <li key={o.id}>
                  <label className="flex cursor-pointer items-center gap-3 py-2 text-sm">
                    <input type={bulk ? "checkbox" : "radio"} name="member" checked={selected.includes(o.id)} onChange={() => toggle(o.id)} className="size-4 accent-lime-strong" />
                    <span className="flex-1">{o.name}</span>
                    <span className="text-xs text-text-muted">{o.hint}</span>
                  </label>
                </li>
              ))}
              {options.length === 0 && <li className="py-3 text-sm text-text-muted">No members found.</li>}
            </ul>
          )}
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-text-muted">{selected.length} selected</span>
            <div className="flex gap-2">
              <Button variant="secondary" onClick={close}>
                Cancel
              </Button>
              <Button disabled={!selected.length || assign.isPending} onClick={() => assign.mutate({ plan_id: plan.id, member_ids: selected })}>
                {assign.isPending ? "Assigning…" : "Assign"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </Dialog>
  );
}
