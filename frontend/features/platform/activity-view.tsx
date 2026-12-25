"use client";

import { History } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PageHeader, Pagination, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { QuoteLoader } from "@/components/states/quote-loader";
import { ErrorState } from "@/components/states/error-state";
import { Badge } from "@/components/ui/badge";
import { formatDateTime, humanize } from "@/lib/format";

import { useActivity } from "./api";

export function ActivityView() {
  const [page, setPage] = useState(1);
  const [platformOnly, setPlatformOnly] = useState(true);
  const { data, error, isPending, refetch } = useActivity({
    page,
    platformOnly,
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Activity"
        description="Audit trail across the platform."
        actions={
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-lime-strong"
              checked={platformOnly}
              onChange={(e) => {
                setPlatformOnly(e.target.checked);
                setPage(1);
              }}
            />
            Platform actions only
          </label>
        }
      />
      {isPending ? (
        <QuoteLoader label="Loading activity" />
      ) : error ? (
        <ErrorState
          error={error}
          title="Couldn't load activity"
          onRetry={() => void refetch()}
        />
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={History}
          title="No activity yet"
          description="Platform actions such as registering or suspending gyms appear here."
        />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>When</Th>
                <Th>Action</Th>
                <Th>Gym</Th>
                <Th>By</Th>
                <Th>IP</Th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((a) => (
                <tr key={a.id}>
                  <Td className="whitespace-nowrap text-text-muted">
                    {formatDateTime(a.created_at)}
                  </Td>
                  <Td>
                    {humanize(a.action)}
                    {a.support_session_id && (
                      <Badge tone="warning" className="ml-2">
                        support
                      </Badge>
                    )}
                  </Td>
                  <Td>
                    {a.gym_id ? (
                      <Link
                        href={`/platform/gyms/${a.gym_id}`}
                        className="hover:underline"
                      >
                        {a.gym_name}
                      </Link>
                    ) : (
                      "—"
                    )}
                  </Td>
                  <Td>{a.actor_name ?? "—"}</Td>
                  <Td className="font-mono text-xs text-text-muted">
                    {a.ip ?? "—"}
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
