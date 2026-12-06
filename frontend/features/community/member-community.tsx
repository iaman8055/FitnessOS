"use client";

import { Award, Bell, CalendarDays, Trophy } from "lucide-react";
import { useState } from "react";

import { EmptyState } from "@/components/states/empty-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, humanize } from "@/lib/format";
import { cn } from "@/lib/utils";

import {
  communityError,
  eventWhen,
  PHASE_TONE,
  useCompetitions,
  useEvents,
  useJoinCompetition,
  useLeaderboard,
  useMyRegistration,
  useNotices,
  useReadNotice,
  useWall,
  type Competition,
} from "./api";
import { WallGrid } from "./achievements-view";
import { fmtScore, LeaderboardTable } from "./competitions-view";
import { capacityText } from "./events-view";
import { FeedList, LockedOr } from "./feed-view";

const TABS = [
  { key: "feed", label: "Feed" },
  { key: "events", label: "Events" },
  { key: "challenges", label: "Challenges" },
  { key: "wall", label: "Wall of Fame" },
] as const;

export function MemberCommunity() {
  const [tab, setTab] = useState<(typeof TABS)[number]["key"]>("feed");
  return (
    <div className="space-y-4">
      <h1 className="pt-2 font-display text-3xl font-extrabold tracking-tight">Community</h1>
      <div role="tablist" aria-label="Community" className="flex overflow-x-auto rounded-md border border-border p-0.5 text-sm font-medium">
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={cn("flex-1 whitespace-nowrap rounded px-3 py-1.5", tab === t.key ? "bg-obsidian text-cloud dark:bg-lime dark:text-obsidian" : "text-text-muted")}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === "feed" && (
        <>
          <NoticeList />
          <FeedList scope="me" />
        </>
      )}
      {tab === "events" && <MemberEvents />}
      {tab === "challenges" && <MemberChallenges />}
      {tab === "wall" && <MemberWall />}
    </div>
  );
}

/** Live notices, important first; tapping marks them read. Also used on the member home. */
export function NoticeList({ unreadOnly = false }: { unreadOnly?: boolean }) {
  const { data } = useNotices("me");
  const read = useReadNotice("me");
  const [openId, setOpenId] = useState<string | null>(null);
  const items = (data ?? []).filter((n) => !unreadOnly || !n.is_read);
  if (items.length === 0) return null;
  return (
    <section aria-label="Notices" className="space-y-2">
      {items.slice(0, unreadOnly ? 3 : 20).map((n) => {
        const open = openId === n.id;
        return (
          <div key={n.id} className={cn("rounded-lg border p-3", n.priority === "important" ? "border-warning" : "border-border")}>
            <button
              type="button"
              aria-expanded={open}
              className="flex w-full items-start gap-2 text-left"
              onClick={() => {
                setOpenId(open ? null : n.id);
                if (!n.is_read) read.mutate(n.id);
              }}
            >
              <Bell aria-hidden className={cn("mt-0.5 size-4 shrink-0", n.priority === "important" ? "text-warning" : "text-text-muted")} />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2 text-sm font-semibold">
                  {n.title}
                  {!n.is_read && <span className="size-2 rounded-full bg-lime" aria-label="Unread" />}
                </span>
                <span className="block text-xs text-text-muted">
                  {humanize(n.category)} · {formatDate(n.publish_at)}
                </span>
              </span>
            </button>
            {open && <p className="mt-2 whitespace-pre-line pl-6 text-sm">{n.body}</p>}
          </div>
        );
      })}
    </section>
  );
}

function MemberEvents() {
  const { data, error, isPending, refetch } = useEvents("me");
  const reg = useMyRegistration();
  if (isPending) return <Skeleton className="h-40" />;
  if (error) return <LockedOr error={error} title="Couldn't load events" onRetry={() => void refetch()} />;
  if (data.length === 0) return <EmptyState icon={CalendarDays} title="No upcoming events" description="Events from your gym show up here." />;
  return (
    <div className="space-y-3">
      {reg.error && <Alert tone="danger">{communityError(reg.error)}</Alert>}
      {data.map((e) => (
        <article key={e.id} className="space-y-2 rounded-lg border border-border p-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="font-semibold">{e.title}</h2>
              <p className="text-sm text-text-muted">{eventWhen(e)}</p>
              {e.location && <p className="text-xs text-text-muted">{e.location}</p>}
            </div>
            {e.status === "cancelled" ? (
              <Badge tone="danger">Cancelled</Badge>
            ) : e.my_status ? (
              <Badge tone={e.my_status === "waitlisted" ? "warning" : "success"}>{e.my_status === "waitlisted" ? `Waitlist #${e.my_waitlist_position ?? ""}` : humanize(e.my_status)}</Badge>
            ) : null}
          </div>
          {e.description && <p className="whitespace-pre-line text-sm">{e.description}</p>}
          {e.status === "cancelled" ? (
            e.cancel_reason && <p className="text-sm text-text-muted">{e.cancel_reason}</p>
          ) : (
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs text-text-muted">{e.capacity ? (e.spots_left ? `${e.spots_left} spot(s) left` : "Full, join the waitlist") : capacityText(e)}</p>
              {e.my_status === "registered" || e.my_status === "waitlisted" ? (
                <Button size="sm" variant="secondary" disabled={reg.isPending} onClick={() => reg.mutate({ id: e.id, register: false })}>
                  Cancel
                </Button>
              ) : e.registration_open && e.my_status !== "attended" ? (
                <Button size="sm" disabled={reg.isPending} onClick={() => reg.mutate({ id: e.id, register: true })}>
                  {e.capacity && !e.spots_left ? "Join waitlist" : "Register"}
                </Button>
              ) : (
                <span className="text-xs text-text-muted">Registration closed</span>
              )}
            </div>
          )}
        </article>
      ))}
    </div>
  );
}

function MemberChallenges() {
  const { data, error, isPending, refetch } = useCompetitions("me");
  const join = useJoinCompetition();
  const [board, setBoard] = useState<Competition | null>(null);
  if (isPending) return <Skeleton className="h-40" />;
  if (error) return <LockedOr error={error} title="Couldn't load challenges" onRetry={() => void refetch()} />;
  if (data.length === 0) return <EmptyState icon={Trophy} title="No challenges yet" description="When your gym runs a challenge, join it here." />;
  return (
    <div className="space-y-3">
      {join.error && <Alert tone="danger">{communityError(join.error)}</Alert>}
      {data.map((c) => (
        <article key={c.id} className="space-y-2 rounded-lg border border-border p-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="font-semibold">{c.title}</h2>
              <p className="text-sm text-text-muted">
                {c.metric_label} · {formatDate(c.starts_on)} – {formatDate(c.ends_on)}
              </p>
            </div>
            <Badge tone={PHASE_TONE[c.phase]}>{humanize(c.phase)}</Badge>
          </div>
          {c.description && <p className="whitespace-pre-line text-sm">{c.description}</p>}
          {c.rules && (
            <details className="text-sm">
              <summary className="cursor-pointer text-text-muted">Rules</summary>
              <p className="mt-1 whitespace-pre-line">{c.rules}</p>
            </details>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-text-muted">{c.participants} taking part</p>
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" onClick={() => setBoard(c)}>
                Leaderboard
              </Button>
              {c.joined ? (
                c.phase !== "finished" && (
                  <Button size="sm" variant="ghost" disabled={join.isPending} onClick={() => join.mutate({ id: c.id, join: false })}>
                    Leave
                  </Button>
                )
              ) : (
                c.phase !== "finished" && (
                  <Button size="sm" disabled={join.isPending} onClick={() => join.mutate({ id: c.id, join: true })}>
                    Join
                  </Button>
                )
              )}
            </div>
          </div>
        </article>
      ))}
      {board && <BoardDialog competition={board} onClose={() => setBoard(null)} />}
    </div>
  );
}

function BoardDialog({ competition: c, onClose }: { competition: Competition; onClose: () => void }) {
  const { data, error } = useLeaderboard("me", c.id);
  return (
    <Dialog open onClose={onClose} title={c.title} description={c.metric_label}>
      {error ? (
        <Alert tone="danger">{communityError(error)}</Alert>
      ) : !data ? (
        <Skeleton className="h-32" />
      ) : (
        <div className="space-y-3">
          {data.my_score !== null && (
            <p className="rounded-md bg-surface-muted p-3 text-sm">
              You: <span className="font-semibold">{fmtScore(data.my_score)}{data.unit ? ` ${data.unit}` : ""}</span>
              {data.my_rank && `, place ${data.my_rank}`}
              {data.my_hidden && ". You're hidden from the leaderboard (change this in Profile → Privacy)."}
            </p>
          )}
          <LeaderboardTable data={data} />
        </div>
      )}
    </Dialog>
  );
}

function MemberWall() {
  const { data, error, isPending, refetch } = useWall("me");
  if (isPending) return <Skeleton className="h-40" />;
  if (error) return <LockedOr error={error} title="Couldn't load the Wall of Fame" onRetry={() => void refetch()} />;
  if (data.length === 0) return <EmptyState icon={Award} title="No achievements yet" description="Share yours from your profile; the gym approves it first." />;
  return <WallGrid items={data} />;
}
