"use client";

import { MessageCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { PageHeader } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { STATUS_LABEL, STATUS_TONE, leadError } from "@/features/leads/api";
import { LeadsTabs, NewLeadButton } from "@/features/leads/lead-dialogs";
import { ApiError } from "@/lib/api/errors";
import { formatDateTime, formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

import { useConversation, useConversations, useMarkRead, type Conversation } from "./api";
import { ChatThread, Composer } from "./chat";

export function InboxView() {
  const [search, setSearch] = useState("");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const list = useConversations({ q: search.trim().length >= 2 ? search.trim() : undefined, unreadOnly });
  const locked = list.error instanceof ApiError && list.error.isFeatureLocked;

  return (
    <div className="space-y-5">
      <PageHeader title="Enquiries" description="WhatsApp messages to the gym's business number. New numbers become enquiries automatically." actions={<NewLeadButton />} />
      <LeadsTabs />
      {locked ? (
        <Alert tone="danger">{leadError(list.error)}</Alert>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
          <div className="space-y-3">
            <Input aria-label="Search conversations" placeholder="Name or number" value={search} onChange={(e) => setSearch(e.target.value)} />
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4 accent-lime-strong" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} />
              Unread only
            </label>
            {list.isPending ? (
              <Skeleton className="h-64" />
            ) : list.error ? (
              <ErrorState error={list.error} title="Couldn't load conversations" onRetry={() => void list.refetch()} />
            ) : list.data.length === 0 ? (
              <EmptyState icon={MessageCircle} title="No conversations" description="When someone messages your WhatsApp number it shows up here." />
            ) : (
              <ul className="divide-y divide-border rounded-lg border border-border" aria-label="Conversations">
                {list.data.map((c) => (
                  <li key={c.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(c.id)}
                      aria-current={selected === c.id ? "true" : undefined}
                      className={cn("flex w-full flex-col gap-0.5 px-3 py-2.5 text-left hover:bg-surface-muted", selected === c.id && "bg-surface-muted")}
                    >
                      <span className="flex items-center justify-between gap-2">
                        <span className={cn("truncate text-sm", c.unread_count > 0 ? "font-bold" : "font-medium")}>{title(c)}</span>
                        {c.unread_count > 0 ? <Badge tone="accent">{c.unread_count}</Badge> : c.last_message_at && <span className="text-xs text-text-muted">{formatRelative(c.last_message_at)}</span>}
                      </span>
                      <span className="truncate text-xs text-text-muted">{c.last_message_preview ?? c.contact_phone}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {selected ? <ConversationPane id={selected} /> : <EmptyState icon={MessageCircle} title="Pick a conversation" description="Replies are free-form for 24 hours after their last message." />}
        </div>
      )}
    </div>
  );
}

const title = (c: Conversation) => c.member_name ?? c.lead_name ?? c.contact_name ?? c.contact_phone;

function ConversationPane({ id }: { id: string }) {
  const { data, error, isPending, refetch } = useConversation(id);
  const markRead = useMarkRead();
  const unread = data?.unread_count ?? 0;
  useEffect(() => {
    if (unread > 0 && !markRead.isPending) markRead.mutate(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- mark once per unread batch
  }, [id, unread]);
  if (isPending) return <Skeleton className="h-96" />;
  if (error) return <ErrorState error={error} title="Couldn't load the conversation" onRetry={() => void refetch()} />;
  return (
    <section aria-label={`Conversation with ${title(data)}`} className="space-y-3 rounded-lg border border-border p-4">
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">{title(data)}</h2>
          <p className="text-sm text-text-muted">
            {data.contact_phone}
            {data.contact_name && data.contact_name !== title(data) && ` · WhatsApp name: ${data.contact_name}`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {data.lead_id && (
            <>
              {data.lead_status && <Badge tone={STATUS_TONE[data.lead_status]}>{STATUS_LABEL[data.lead_status]}</Badge>}
              <Link href={`/gym/leads/${data.lead_id}`} className="font-medium text-accent-text hover:underline">
                Open enquiry
              </Link>
            </>
          )}
          {data.member_id && (
            <Link href={`/gym/members/${data.member_id}`} className="font-medium text-accent-text hover:underline">
              Open member
            </Link>
          )}
          {data.opted_out && <Badge tone="danger">Replied STOP</Badge>}
          <Badge tone={data.window_open ? "success" : "neutral"}>{data.window_open ? `Replies open until ${formatDateTime(data.window_closes_at)}` : "Templates only"}</Badge>
        </div>
      </header>
      <ChatThread messages={data.messages} />
      <Composer target={{ conversationId: data.id }} rules={data.rules} defaults={[data.lead_name ?? data.contact_name ?? ""]} />
    </section>
  );
}
