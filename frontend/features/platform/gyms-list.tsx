"use client";

import { Building2, Plus, Search } from "lucide-react";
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
import { formatDate, humanize, statusTone } from "@/lib/format";

import { useGyms, type GymStatus } from "./api";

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
  const q = useDeferredValue(search.trim().length >= 2 ? search.trim() : "");
  const { data, error, isPending, refetch, isFetching } = useGyms({
    q,
    status: status || undefined,
    page,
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
      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1">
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
        <div className="space-y-2" aria-busy="true">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-14 w-full" />
          ))}
        </div>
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
                <Th>Gym</Th>
                <Th>Owner</Th>
                <Th className="text-right">Members</Th>
                <Th className="text-right">Staff</Th>
                <Th className="text-right">Branches</Th>
                <Th>Status</Th>
                <Th>Registered</Th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((g) => (
                <tr key={g.id} className="hover:bg-surface-muted/50">
                  <Td>
                    <Link
                      href={`/platform/gyms/${g.id}`}
                      className="font-medium hover:underline"
                    >
                      {g.name}
                    </Link>
                    <p className="text-xs text-text-muted">{g.slug}</p>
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
                  <Td className="tabular text-right">{g.member_count}</Td>
                  <Td className="tabular text-right">
                    {g.staff_count + g.trainer_count}
                  </Td>
                  <Td className="tabular text-right">{g.branch_count}</Td>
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
