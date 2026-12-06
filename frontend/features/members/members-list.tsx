"use client";

import { Plus, Search, Smartphone, Users } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { PageHeader, Pagination, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/controls";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useBranches } from "@/features/gym-settings/api";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { memberTone, STATUS_LABEL, useMembers, type MemberStatus } from "./api";

type Quick = "" | "expiring" | "balance";

export function MembersList() {
  const { me } = useAuth();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<MemberStatus | "">("");
  const [quick, setQuick] = useState<Quick>("");
  const [branchId, setBranchId] = useState("");
  const [page, setPage] = useState(1);
  const q = useDeferredValue(search.trim().length >= 2 ? search.trim() : "");
  const branches = useBranches();
  const { data, error, isPending, refetch, isFetching } = useMembers({
    q,
    status: status || undefined,
    expiring: quick === "expiring",
    withBalance: quick === "balance",
    branchId: branchId || undefined,
    page,
  });
  const reset = () => setPage(1);
  const filtered = Boolean(q || status || quick || branchId);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Members"
        description="Everyone registered at the gym, their membership and what they owe."
        actions={
          me?.permissions.includes("members.create") && (
            <Button asChild>
              <Link href="/gym/members/new">
                <Plus aria-hidden /> Add member
              </Link>
            </Button>
          )
        }
      />
      <div className="flex flex-col gap-3 lg:flex-row">
        <div className="relative flex-1">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
          <Input
            type="search"
            aria-label="Search members"
            placeholder="Name, phone or member code"
            className="pl-9"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              reset();
            }}
          />
        </div>
        <Select aria-label="Membership status" className="lg:w-44" value={status} onChange={(e) => { setStatus(e.target.value as MemberStatus | ""); reset(); }}>
          <option value="">All statuses</option>
          {(["active", "frozen", "grace", "scheduled", "expired", "none"] as const).map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </Select>
        <Select aria-label="Quick filter" className="lg:w-52" value={quick} onChange={(e) => { setQuick(e.target.value as Quick); reset(); }}>
          <option value="">Everyone</option>
          <option value="expiring">Ending within 7 days</option>
          <option value="balance">With a balance due</option>
        </Select>
        {(branches.data?.length ?? 0) > 1 && (
          <Select aria-label="Branch" className="lg:w-44" value={branchId} onChange={(e) => { setBranchId(e.target.value); reset(); }}>
            <option value="">All branches</option>
            {branches.data!.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </Select>
        )}
      </div>

      {isPending ? (
        <div className="space-y-2" aria-busy="true">
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-14" />
          ))}
        </div>
      ) : error ? (
        <ErrorState error={error} title="Couldn't load members" onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={Users}
          title={filtered ? "No members match" : "No members yet"}
          description={filtered ? "Try another search or filter." : "Add your first member to sell a membership and record payments."}
        />
      ) : (
        <>
          <Table aria-busy={isFetching}>
            <thead>
              <tr>
                <Th>Member</Th>
                <Th>Membership</Th>
                <Th>Ends</Th>
                <Th className="text-right">Balance</Th>
                <Th>Status</Th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((m) => (
                <tr key={m.id} className="hover:bg-surface-muted/50">
                  <Td>
                    <Link href={`/gym/members/${m.id}`} className="font-medium hover:underline">
                      {m.full_name}
                    </Link>
                    <p className="flex items-center gap-1.5 text-xs text-text-muted">
                      {m.member_code}
                      {m.phone && ` · ${m.phone}`}
                      {m.has_app && <Smartphone aria-label="Uses the member app" className="size-3" />}
                    </p>
                  </Td>
                  <Td>{m.current_term?.plan_name ?? <span className="text-text-muted">—</span>}</Td>
                  <Td className="whitespace-nowrap">{m.current_term ? formatDate(m.current_term.end_date) : "—"}</Td>
                  <Td className={`tabular text-right ${m.balance_minor > 0 ? "font-semibold text-danger" : "text-text-muted"}`}>
                    {m.balance_minor > 0 ? formatMoney(m.balance_minor, "INR") : "—"}
                  </Td>
                  <Td>
                    <Badge tone={memberTone(m.status)}>{STATUS_LABEL[m.status]}</Badge>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
        </>
      )}
    </div>
  );
}
