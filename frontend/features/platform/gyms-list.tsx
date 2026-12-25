"use client";

import { Building2, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import {
  PageHeader,
  Pagination,
  SortTh,
  Table,
  Td,
  Th,
} from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { QuoteLoader } from "@/components/states/quote-loader";
import { ErrorState } from "@/components/states/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/controls";
import { Input } from "@/components/ui/input";
import { formatDate, humanize, statusTone } from "@/lib/format";

import { useGyms, type GymSort, type GymStatus } from "./api";

const STATUSES: GymStatus[] = [
  "active",
  "trial",
  "past_due",
  "suspended",
  "expired",
  "closed",
];

export function GymsList() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<GymStatus | "">("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<{ key: GymSort; order: "asc" | "desc" }>({
    key: "created_at",
    order: "desc",
  });
  const sortProps = {
    sort: sort.key,
    order: sort.order,
    onSort: (key: GymSort, order: "asc" | "desc") => {
      setSort({ key, order });
      setPage(1);
    },
  };
  const q = useDeferredValue(search.trim().length >= 2 ? search.trim() : "");
  const { data, error, isPending, refetch, isFetching } = useGyms({
    q,
    status: status || undefined,
    page,
    sort: sort.key,
    order: sort.order,
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Gyms"
        description="Every tenant on the platform, with owner and usage at a glance."
        actions={
          <Button asChild>
            <Link href="/platform/gyms/new">
              <Plus aria-hidden /> Register gym
            </Link>
          </Button>
        }
      />
      <p className="flex items-center gap-2 text-xs text-text-muted">
        <OnlineDot users={1} /> Signed in now (an owner or staff member used the
        dashboard in the last 20 minutes)
      </p>
      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
          {isFetching && !isPending && (
            <span className="pointer-events-none absolute right-3 top-1/2 flex -translate-y-1/2 items-center gap-1.5 text-xs font-medium text-text-muted">
              <span className="size-3 animate-spin rounded-full border-2 border-lime border-t-transparent" />
              Searching…
            </span>
          )}
          <Search
            aria-hidden
            className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted"
          />
          <Input
            type="search"
            aria-label="Search gyms"
            placeholder="Search by name, web address or email"
            className="pl-9"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
        <Select
          aria-label="Filter by status"
          className="sm:w-48"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as GymStatus | "");
            setPage(1);
          }}
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {humanize(s)}
            </option>
          ))}
        </Select>
      </div>

      {isPending ? (
        <QuoteLoader label={q ? "Searching gyms" : "Loading gyms"} />
      ) : error ? (
        <ErrorState
          error={error}
          title="Couldn't load gyms"
          onRetry={() => void refetch()}
        />
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={Building2}
          title={q || status ? "No gyms match" : "No gyms yet"}
          description={
            q || status
              ? "Try another search or status."
              : "Register the first gym to get started."
          }
        />
      ) : (
        <>
          <Table aria-busy={isFetching}>
            <thead>
              <tr>
                <SortTh label="Gym" sortKey="name" {...sortProps} />
                <SortTh label="Owner" sortKey="owner" {...sortProps} />
                <SortTh label="Plan" sortKey="plan" {...sortProps} />
                <SortTh
                  label="Plan ends"
                  sortKey="plan_ends_at"
                  firstOrder="asc"
                  {...sortProps}
                />
                <SortTh
                  label="Members"
                  sortKey="members"
                  firstOrder="desc"
                  align="right"
                  className="text-right"
                  {...sortProps}
                />
                <Th className="text-right">Staff</Th>
                <SortTh label="Status" sortKey="status" {...sortProps} />
                <SortTh
                  label="Registered"
                  sortKey="created_at"
                  firstOrder="desc"
                  {...sortProps}
                />
              </tr>
            </thead>
            <tbody>
              {data.items.map((g) => (
                <tr key={g.id} className="hover:bg-surface-muted/50">
                  <Td>
                    <span className="flex items-center gap-2">
                      <OnlineDot users={g.online_users} />
                      <Link
                        href={`/platform/gyms/${g.id}`}
                        className="font-medium hover:underline"
                      >
                        {g.name}
                      </Link>
                    </span>
                    <p className="pl-4 text-xs text-text-muted">{g.slug}</p>
                  </Td>
                  <Td>
                    {g.owner_name ? (
                      <>
                        <p>{g.owner_name}</p>
                        <p className="text-xs text-text-muted">
                          {g.owner_email}
                        </p>
                      </>
                    ) : (
                      <span className="text-text-muted">
                        Invitation pending
                      </span>
                    )}
                  </Td>
                  <Td>
                    {g.plan_name ? (
                      <>
                        <p>{g.plan_name}</p>
                        <p className="text-xs text-text-muted">
                          {g.plan_started_at
                            ? `Since ${formatDate(g.plan_started_at)}`
                            : ""}
                          {g.subscription_status === "trialing"
                            ? " · trial"
                            : ""}
                        </p>
                      </>
                    ) : (
                      <span className="text-text-muted">No plan</span>
                    )}
                  </Td>
                  <Td
                    className={
                      planEndsSoon(g.plan_ends_at)
                        ? "font-medium text-warning"
                        : "text-text-muted"
                    }
                  >
                    {g.plan_ends_at ? formatDate(g.plan_ends_at) : "—"}
                  </Td>
                  <Td className="tabular text-right">{g.member_count}</Td>
                  <Td className="tabular text-right">
                    {g.staff_count + g.trainer_count}
                  </Td>
                  <Td>
                    <Badge tone={statusTone(g.status)}>
                      {humanize(g.status)}
                    </Badge>
                  </Td>
                  <Td className="text-text-muted">
                    {formatDate(g.created_at)}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <Pagination
            page={data.page}
            pageSize={data.page_size}
            total={data.total}
            onPage={setPage}
          />
        </>
      )}
    </div>
  );
}

/** Plan renews or ends within a week. */
function planEndsSoon(iso: string | null | undefined): boolean {
  if (!iso) return false;
  const days = (new Date(iso).getTime() - Date.now()) / 86_400_000;
  return days >= 0 && days <= 7;
}

function OnlineDot({ users }: { users: number }) {
  if (users <= 0)
    return <span aria-hidden className="inline-block size-2 shrink-0" />;
  return (
    <span
      className="relative inline-flex size-2 shrink-0"
      title={`${users} owner/staff signed in now`}
      aria-label={`Online: ${users} signed in`}
      role="img"
    >
      <span className="absolute inline-flex size-full animate-ping rounded-full bg-success opacity-60" />
      <span className="relative inline-flex size-2 rounded-full bg-success" />
    </span>
  );
}
