"use client";

import { Cake, Megaphone } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type FormEvent } from "react";

import { PageHeader } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, Textarea } from "@/components/ui/controls";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useBranches } from "@/features/gym-settings/api";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { cn } from "@/lib/utils";

import { communityError, useBirthdays, useCreatePost, useFeed, type Scope } from "./api";
import { PostCard } from "./post-card";

type Tab = { href: string; label: string; perm?: string };

const TABS: Record<"gym" | "trainer", Tab[]> = {
  gym: [
    { href: "/gym/community", label: "Feed" },
    { href: "/gym/community/notices", label: "Notices" },
    { href: "/gym/community/events", label: "Events" },
    { href: "/gym/community/competitions", label: "Competitions" },
    { href: "/gym/community/achievements", label: "Wall of Fame" },
    { href: "/gym/community/moderation", label: "Moderation", perm: "community.manage" },
  ],
  trainer: [
    { href: "/trainer/events", label: "Events" },
    { href: "/trainer/events/feed", label: "Feed" },
    { href: "/trainer/events/competitions", label: "Competitions" },
  ],
};

export function CommunityTabs({ surface = "gym" }: { surface?: "gym" | "trainer" }) {
  const pathname = usePathname();
  const { me } = useAuth();
  return (
    <nav aria-label="Community" className="flex gap-1 overflow-x-auto border-b border-border">
      {TABS[surface]
        .filter((t) => !t.perm || me?.permissions.includes(t.perm))
        .map((t) => (
          <Link
            key={t.href}
            href={t.href}
            aria-current={pathname === t.href ? "page" : undefined}
            className={cn(
              "whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium",
              pathname === t.href ? "border-lime-strong text-text" : "border-transparent text-text-muted hover:text-text",
            )}
          >
            {t.label}
          </Link>
        ))}
    </nav>
  );
}

/** Feature-locked screens explain why instead of showing an error. */
export function LockedOr({ error, onRetry, title }: { error: unknown; onRetry: () => void; title: string }) {
  return error instanceof ApiError && error.isFeatureLocked ? <Alert tone="danger">{communityError(error)}</Alert> : <ErrorState error={error} title={title} onRetry={onRetry} />;
}

export function FeedList({ scope, canModerate = false, includeHidden = false }: { scope: Scope; canModerate?: boolean; includeHidden?: boolean }) {
  const feed = useFeed(scope, includeHidden);
  if (feed.isPending) return <Skeleton className="h-64" />;
  if (feed.error) return <LockedOr error={feed.error} title="Couldn't load the feed" onRetry={() => void feed.refetch()} />;
  const posts = feed.data.pages.flatMap((p) => p.items);
  const birthdays = feed.data.pages[0]?.birthdays_today ?? [];
  return (
    <div className="space-y-4">
      {birthdays.length > 0 && (
        <div className="flex items-start gap-3 rounded-lg border border-border bg-surface p-4 text-sm">
          <Cake aria-hidden className="mt-0.5 size-5 shrink-0 text-accent-text" />
          <p>
            <span className="font-semibold">Happy birthday</span> to {birthdays.join(", ")}! 🎉
          </p>
        </div>
      )}
      {posts.length === 0 ? (
        <EmptyState icon={Megaphone} title="Nothing here yet" description="Announcements, events, challenges and achievements show up here." />
      ) : (
        posts.map((p) => <PostCard key={p.id} post={p} scope={scope} canModerate={canModerate} />)
      )}
      {feed.hasNextPage && (
        <div className="flex justify-center">
          <Button variant="secondary" disabled={feed.isFetchingNextPage} onClick={() => void feed.fetchNextPage()}>
            {feed.isFetchingNextPage ? "Loading…" : "Show older posts"}
          </Button>
        </div>
      )}
    </div>
  );
}

export function StaffFeedView({ surface = "gym" }: { surface?: "gym" | "trainer" }) {
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const manager = can("community.manage");
  const [showHidden, setShowHidden] = useState(false);
  return (
    <div className="space-y-5">
      <PageHeader title="Community" description="What members see in their app: announcements, events, challenges and achievements." />
      <CommunityTabs surface={surface} />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="space-y-4">
          {can("community.post") && <Composer manager={manager} />}
          {manager && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4 accent-lime-strong" checked={showHidden} onChange={(e) => setShowHidden(e.target.checked)} />
              Show removed posts
            </label>
          )}
          <FeedList scope="gym" canModerate={manager} includeHidden={showHidden} />
        </div>
        {manager && <BirthdaysCard />}
      </div>
    </div>
  );
}

function Composer({ manager }: { manager: boolean }) {
  const create = useCreatePost();
  const branches = useBranches();
  const [key, setKey] = useState(0);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate(
      {
        kind: manager ? "announcement" : "trainer_post",
        title: String(f.get("title") ?? "").trim() || null,
        body: String(f.get("body") ?? "").trim(),
        branch_id: String(f.get("branch_id") ?? "") || null,
        pinned: f.get("pinned") === "on",
        allow_comments: f.get("allow_comments") === "on",
      },
      { onSuccess: () => setKey((k) => k + 1) },
    );
  };
  return (
    <Card>
      <CardContent className="pt-5">
        <form key={key} onSubmit={submit} className="space-y-3">
          {create.error && <Alert tone="danger">{communityError(create.error)}</Alert>}
          <Input name="title" aria-label="Title (optional)" placeholder="Title (optional)" maxLength={120} />
          <Textarea name="body" aria-label="Post" required maxLength={5000} rows={3} placeholder={manager ? "Share an announcement with members" : "Share a tip or update with members"} />
          <div className="flex flex-wrap items-center gap-3 text-sm">
            {(branches.data?.length ?? 0) > 1 && (
              <Select name="branch_id" aria-label="Who sees it" className="w-auto" defaultValue="">
                <option value="">All branches</option>
                {branches.data?.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} only
                  </option>
                ))}
              </Select>
            )}
            <label className="flex items-center gap-2">
              <input type="checkbox" name="allow_comments" defaultChecked className="size-4 accent-lime-strong" /> Allow comments
            </label>
            {manager && (
              <label className="flex items-center gap-2">
                <input type="checkbox" name="pinned" className="size-4 accent-lime-strong" /> Pin to top
              </label>
            )}
            <Button type="submit" className="ml-auto" disabled={create.isPending}>
              {create.isPending ? "Posting…" : "Post"}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function BirthdaysCard() {
  const { data, error } = useBirthdays(7);
  if (error) return null;
  return (
    <Card className="h-fit">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Cake aria-hidden className="size-4" /> Birthdays this week
        </CardTitle>
      </CardHeader>
      <CardContent>
        {!data ? (
          <Skeleton className="h-16" />
        ) : data.length === 0 ? (
          <p className="text-sm text-text-muted">No birthdays in the next 7 days.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {data.map((b) => (
              <li key={b.member_id} className="flex items-center justify-between gap-2">
                <span>
                  <span className="font-medium">{b.member_name}</span>
                  <span className="block text-xs text-text-muted">
                    {new Date(2000, b.month - 1, b.day).toLocaleDateString(undefined, { day: "numeric", month: "short" })} · {b.in_days === 0 ? "today" : `in ${b.in_days} day(s)`}
                  </span>
                </span>
                <Badge tone={b.shared ? "success" : "neutral"}>{b.shared ? "Shown in app" : "Private"}</Badge>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-xs text-text-muted">Members choose whether their birthday appears in the app (day and month only). Private birthdays are for staff greetings only.</p>
      </CardContent>
    </Card>
  );
}
