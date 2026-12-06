"use client";

import { AlarmClock, CalendarCheck, Inbox, MessageCircle, Percent, UserPlus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PageHeader, Pagination, StatCard, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/controls";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatDateTime, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

import {
  CHANNEL_LABEL,
  SOURCE_LABEL,
  STATUS_LABEL,
  STATUS_TONE,
  useFollowups,
  useLeads,
  usePipeline,
  type Followup,
  type Lead,
  type LeadFilters,
  type LeadSource,
  type LeadStatus,
} from "./api";
import { CompleteFollowupDialog, LeadsTabs, NewLeadButton } from "./lead-dialogs";

function MineToggle({ mine, onChange }: { mine: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" className="size-4 accent-lime-strong" checked={mine} onChange={(e) => onChange(e.target.checked)} />
      Only my enquiries
    </label>
  );
}

function NextTouch({ lead }: { lead: Lead }) {
  if (!lead.next_followup_at) return <span className="text-text-muted">No follow-up</span>;
  return <span className={cn(lead.overdue && "font-medium text-danger")}>{lead.overdue ? `Overdue · ${formatRelative(lead.next_followup_at)}` : formatDateTime(lead.next_followup_at)}</span>;
}

function LeadCard({ lead }: { lead: Lead }) {
  return (
    <li>
      <Link href={`/gym/leads/${lead.id}`} className="block space-y-1.5 rounded-md border border-border bg-surface p-3 text-sm hover:border-text-muted">
        <span className="flex items-start justify-between gap-2">
          <span className="font-semibold">{lead.name}</span>
          {lead.unread_messages > 0 && (
            <Badge tone="accent" aria-label={`${lead.unread_messages} unread messages`}>
              <MessageCircle aria-hidden className="size-3" /> {lead.unread_messages}
            </Badge>
          )}
        </span>
        {lead.interest && <span className="block truncate text-text-muted">{lead.interest}</span>}
        <span className="block text-xs">
          <NextTouch lead={lead} />
        </span>
        <span className="flex flex-wrap items-center gap-1.5 text-xs text-text-muted">
          <Badge tone="neutral">{SOURCE_LABEL[lead.source]}</Badge>
          {lead.assigned_name && <span>{lead.assigned_name}</span>}
        </span>
      </Link>
    </li>
  );
}

export function PipelineView() {
  const [mine, setMine] = useState(false);
  const { data, error, isPending, refetch } = usePipeline(mine);
  const stats = data?.stats;
  return (
    <div className="space-y-5">
      <PageHeader title="Enquiries" description="Every prospect from first contact to joining, with follow-ups so nobody slips through." actions={<NewLeadButton />} />
      <LeadsTabs />
      <MineToggle mine={mine} onChange={setMine} />
      {isPending ? (
        <Skeleton className="h-96" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load the pipeline" onRetry={() => void refetch()} />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <StatCard label="Open enquiries" value={stats!.open} icon={Inbox} />
            <StatCard label="Follow-ups due today" value={stats!.followups_due_today} icon={CalendarCheck} />
            <StatCard label="Overdue" value={<span className={stats!.followups_overdue ? "text-danger" : ""}>{stats!.followups_overdue}</span>} icon={AlarmClock} />
            <StatCard label="Joined this month" value={stats!.converted_this_month} hint={`${stats!.new_this_month} new this month`} icon={UserPlus} />
            <StatCard
              label="Conversion (90 days)"
              value={stats!.conversion_rate_90d === null ? "–" : `${Math.round(stats!.conversion_rate_90d * 100)}%`}
              hint="Joined ÷ (joined + lost)"
              icon={Percent}
            />
          </div>
          <div className="flex gap-3 overflow-x-auto pb-2" role="list" aria-label="Pipeline">
            {data.columns.map((col) => (
              <section key={col.status} role="listitem" aria-label={STATUS_LABEL[col.status]} className="flex w-72 shrink-0 flex-col rounded-lg bg-surface-muted p-2">
                <h2 className="flex items-center justify-between px-1 pb-2 text-sm font-semibold">
                  <span className="flex items-center gap-2">
                    <Badge tone={STATUS_TONE[col.status]}>{STATUS_LABEL[col.status]}</Badge>
                    {(col.status === "converted" || col.status === "lost") && <span className="text-xs font-normal text-text-muted">last 30 days</span>}
                  </span>
                  <span className="text-text-muted">{col.count}</span>
                </h2>
                {col.leads.length === 0 ? (
                  <p className="px-1 py-6 text-center text-xs text-text-muted">Nothing here</p>
                ) : (
                  <ul className="space-y-2">
                    {col.leads.map((l) => (
                      <LeadCard key={l.id} lead={l} />
                    ))}
                  </ul>
                )}
                {col.count > col.leads.length && (
                  <Link href={`/gym/leads/list?status=${col.status}`} className="px-1 pt-2 text-xs font-medium text-accent-text hover:underline">
                    See all {col.count}
                  </Link>
                )}
              </section>
            ))}
          </div>
          {Object.keys(stats!.by_source_90d).length > 0 && (
            <p className="text-sm text-text-muted">
              Sources, last 90 days:{" "}
              {Object.entries(stats!.by_source_90d)
                .sort((a, b) => b[1] - a[1])
                .map(([k, v]) => `${SOURCE_LABEL[k as LeadSource] ?? k} ${v}`)
                .join(" · ")}
            </p>
          )}
        </>
      )}
    </div>
  );
}

const ALL_STATUSES = Object.keys(STATUS_LABEL) as LeadStatus[];

export function LeadsListView({ initialStatus }: { initialStatus?: LeadStatus }) {
  const [f, setF] = useState<LeadFilters>({ page: 1, status: initialStatus ? [initialStatus] : undefined });
  const [search, setSearch] = useState("");
  const { data, error, isPending, refetch } = useLeads({ ...f, q: search.trim().length >= 2 ? search.trim() : undefined });
  const set = (patch: Partial<LeadFilters>) => setF((x) => ({ ...x, ...patch, page: 1 }));
  return (
    <div className="space-y-5">
      <PageHeader title="Enquiries" description="Search and filter every enquiry, open or closed." actions={<NewLeadButton />} />
      <LeadsTabs />
      <div className="flex flex-wrap items-end gap-3">
        <Input aria-label="Search enquiries" placeholder="Name, phone or email" value={search} onChange={(e) => setSearch(e.target.value)} className="w-64" />
        <Select aria-label="Status" value={f.status?.[0] ?? ""} onChange={(e) => set({ status: e.target.value ? [e.target.value as LeadStatus] : undefined })} className="w-44">
          <option value="">All statuses</option>
          {ALL_STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </Select>
        <Select aria-label="Source" value={f.source ?? ""} onChange={(e) => set({ source: (e.target.value || undefined) as LeadSource | undefined })} className="w-40">
          <option value="">All sources</option>
          {Object.entries(SOURCE_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
        <Select aria-label="Follow-up" value={f.due ?? ""} onChange={(e) => set({ due: (e.target.value || undefined) as LeadFilters["due"] })} className="w-48">
          <option value="">Any follow-up</option>
          <option value="overdue">Overdue</option>
          <option value="today">Due by end of today</option>
          <option value="none">No follow-up booked</option>
        </Select>
        <MineToggle mine={!!f.mine} onChange={(mine) => set({ mine })} />
      </div>
      {isPending ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load enquiries" onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <EmptyState icon={Inbox} title="No enquiries match" description="Add walk-ins and calls here; WhatsApp messages from new numbers appear automatically." />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Enquiry</Th>
                <Th>Status</Th>
                <Th>Source</Th>
                <Th>Next follow-up</Th>
                <Th>Owner</Th>
                <Th>Added</Th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((l) => (
                <tr key={l.id}>
                  <Td>
                    <Link href={`/gym/leads/${l.id}`} className="font-medium hover:underline">
                      {l.name}
                    </Link>
                    <span className="block text-xs text-text-muted">{l.phone ?? l.email}</span>
                  </Td>
                  <Td>
                    <Badge tone={STATUS_TONE[l.status]}>{STATUS_LABEL[l.status]}</Badge>
                  </Td>
                  <Td>{SOURCE_LABEL[l.source]}</Td>
                  <Td className="text-sm">{l.status === "converted" || l.status === "lost" ? "–" : <NextTouch lead={l} />}</Td>
                  <Td>{l.assigned_name ?? <span className="text-text-muted">Unassigned</span>}</Td>
                  <Td className="whitespace-nowrap text-sm text-text-muted">{formatDate(l.created_at)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={(page) => setF((x) => ({ ...x, page }))} />
        </>
      )}
    </div>
  );
}

export function FollowupList({ items, compact = false }: { items: Followup[]; compact?: boolean }) {
  const [completing, setCompleting] = useState<Followup | null>(null);
  return (
    <>
      <ul className="divide-y divide-border">
        {items.map((f) => (
          <li key={f.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <Link href={`/gym/leads/${f.lead_id}`} className="font-medium hover:underline">
                {f.lead_name}
              </Link>
              <p className={cn("text-sm", f.overdue ? "text-danger" : "text-text-muted")}>
                {CHANNEL_LABEL[f.channel]} · {f.overdue ? `overdue, ${formatRelative(f.due_at)}` : formatDateTime(f.due_at)}
                {!compact && f.assigned_name && ` · ${f.assigned_name}`}
              </p>
              {f.note && <p className="truncate text-sm">{f.note}</p>}
            </div>
            <div className="flex shrink-0 gap-2">
              {f.lead_phone && !compact && (
                <Button asChild size="sm" variant="secondary">
                  <a href={`tel:${f.lead_phone}`}>Call</a>
                </Button>
              )}
              <Button size="sm" onClick={() => setCompleting(f)}>
                Done
              </Button>
            </div>
          </li>
        ))}
      </ul>
      {completing && <CompleteFollowupDialog followup={completing} onClose={() => setCompleting(null)} />}
    </>
  );
}

export function FollowupsView() {
  const [window, setWindow] = useState<"due" | "week">("due");
  const [mine, setMine] = useState(true);
  const { data, error, isPending, refetch } = useFollowups(window, mine);
  return (
    <div className="space-y-5">
      <PageHeader title="Enquiries" description="Calls, messages and visits to do. Logging the outcome books the next one." actions={<NewLeadButton />} />
      <LeadsTabs />
      <div className="flex flex-wrap items-center gap-4">
        <div role="tablist" aria-label="Period" className="flex rounded-md border border-border p-0.5 text-sm font-medium">
          {(
            [
              ["due", "Due now"],
              ["week", "Next 7 days"],
            ] as const
          ).map(([k, label]) => (
            <button
              key={k}
              role="tab"
              aria-selected={window === k}
              onClick={() => setWindow(k)}
              className={cn("rounded px-3 py-1.5", window === k ? "bg-obsidian text-cloud dark:bg-lime dark:text-obsidian" : "text-text-muted")}
            >
              {label}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="size-4 accent-lime-strong" checked={mine} onChange={(e) => setMine(e.target.checked)} />
          Only mine
        </label>
      </div>
      {isPending ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load follow-ups" onRetry={() => void refetch()} />
      ) : data.length === 0 ? (
        <EmptyState icon={CalendarCheck} title="All caught up" description={window === "due" ? "No follow-ups due right now." : "Nothing booked for the next 7 days."} />
      ) : (
        <Card>
          <CardContent className="pt-2">
            <FollowupList items={data} />
          </CardContent>
        </Card>
      )}
    </div>
  );
}

/** Dashboard card: pipeline numbers + the next follow-ups. */
export function LeadsSummaryCard() {
  const pipeline = usePipeline(false);
  const due = useFollowups("due", false);
  if (pipeline.error) return null;
  const s = pipeline.data?.stats;
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div>
          <CardTitle>Enquiries</CardTitle>
          <CardDescription>
            {s ? `${s.open} open · ${s.new_this_month} new and ${s.converted_this_month} joined this month` : "Loading…"}
          </CardDescription>
        </div>
        <Button asChild size="sm" variant="secondary">
          <Link href="/gym/leads">Open pipeline</Link>
        </Button>
      </CardHeader>
      <CardContent>
        {!due.data ? (
          <Skeleton className="h-24" />
        ) : due.data.length === 0 ? (
          <p className="text-sm text-text-muted">No follow-ups due. Nice.</p>
        ) : (
          <>
            <p className="mb-1 text-sm font-medium">
              {due.data.length} follow-up(s) due{s && s.followups_overdue > 0 ? `, ${s.followups_overdue} overdue` : ""}
            </p>
            <FollowupList items={due.data.slice(0, 5)} compact />
          </>
        )}
      </CardContent>
    </Card>
  );
}
