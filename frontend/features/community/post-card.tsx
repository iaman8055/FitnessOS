"use client";

import { CalendarDays, EyeOff, Flag, MessageCircle, Pin, Trash2, Trophy } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { formatRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

import { communityError, REACTIONS, useAddComment, useComments, useHidePost, useReact, useRemoveComment, useReport, type Post, type Scope } from "./api";

const KIND: Record<Post["kind"], { label: string; icon?: typeof Trophy }> = {
  announcement: { label: "Announcement" },
  trainer_post: { label: "From your trainer" },
  achievement: { label: "Achievement", icon: Trophy },
  event: { label: "Event", icon: CalendarDays },
  competition: { label: "Challenge", icon: Trophy },
};

export function PostCard({ post, scope, canModerate = false }: { post: Post; scope: Scope; canModerate?: boolean }) {
  const react = useReact(scope);
  const hide = useHidePost();
  const [open, setOpen] = useState(false);
  const [reporting, setReporting] = useState<{ type: "post" | "comment"; id: string } | null>(null);
  const [hiding, setHiding] = useState(false);
  const kind = KIND[post.kind];
  const Icon = kind.icon;
  const total = Object.values(post.reactions).reduce((a, b) => a + b, 0);

  return (
    <article className={cn("space-y-3 rounded-lg border border-border bg-surface p-4", post.status === "hidden" && "opacity-70")}>
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2 text-xs text-text-muted">
            {post.pinned && (
              <span className="inline-flex items-center gap-1 font-medium text-accent-text">
                <Pin aria-hidden className="size-3" /> Pinned
              </span>
            )}
            <span className="inline-flex items-center gap-1">
              {Icon && <Icon aria-hidden className="size-3" />}
              {kind.label}
            </span>
            <span>·</span>
            <span>{post.author.name}</span>
            <span>·</span>
            <time dateTime={post.published_at}>{formatRelative(post.published_at)}</time>
            {post.branch_name && <Badge tone="neutral">{post.branch_name}</Badge>}
          </p>
          {post.title && <h3 className="mt-1 font-semibold">{post.title}</h3>}
        </div>
        {scope === "gym" && (post.is_mine || canModerate) && post.status === "published" && (
          <Button size="icon" variant="ghost" aria-label="Remove post" onClick={() => setHiding(true)}>
            <EyeOff />
          </Button>
        )}
        {scope === "gym" && canModerate && post.status === "hidden" && (
          <Button size="sm" variant="secondary" disabled={hide.isPending} onClick={() => hide.mutate({ id: post.id, reason: null })}>
            Restore
          </Button>
        )}
        {scope === "me" && (
          <Button size="icon" variant="ghost" aria-label="Report post" onClick={() => setReporting({ type: "post", id: post.id })}>
            <Flag />
          </Button>
        )}
      </header>
      {post.status === "hidden" && <Alert tone="danger">Hidden from members{post.hidden_reason ? `: ${post.hidden_reason}` : ""}.</Alert>}
      <p className="whitespace-pre-line text-sm">{post.body}</p>

      <div className="flex flex-wrap items-center gap-1.5">
        {REACTIONS.map((r) => {
          const n = post.reactions[r.key] ?? 0;
          const mine = post.my_reaction === r.key;
          return (
            <button
              key={r.key}
              type="button"
              aria-pressed={mine}
              aria-label={`${r.label}${n ? `, ${n}` : ""}`}
              disabled={react.isPending || post.status !== "published"}
              onClick={() => react.mutate({ id: post.id, reaction: mine ? null : r.key })}
              className={cn(
                "inline-flex h-8 items-center gap-1 rounded-full border px-2.5 text-sm",
                mine ? "border-accent-text bg-accent/20 font-semibold" : "border-border hover:bg-surface-muted",
              )}
            >
              <span aria-hidden>{r.emoji}</span>
              {n > 0 && <span className="tabular text-xs">{n}</span>}
            </button>
          );
        })}
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          className="ml-auto inline-flex h-8 items-center gap-1 rounded-full px-2.5 text-sm text-text-muted hover:text-text"
        >
          <MessageCircle aria-hidden className="size-4" />
          {post.comment_count > 0 ? `${post.comment_count} comment${post.comment_count === 1 ? "" : "s"}` : post.allow_comments ? "Comment" : "Comments off"}
        </button>
        <span className="sr-only">{total} reactions</span>
      </div>
      {react.error && <Alert tone="danger">{communityError(react.error)}</Alert>}

      {open && <Comments post={post} scope={scope} canModerate={canModerate} onReport={(id) => setReporting({ type: "comment", id })} />}
      {reporting && <ReportDialog target={reporting} onClose={() => setReporting(null)} />}
      <HideDialog open={hiding} postId={post.id} onClose={() => setHiding(false)} />
    </article>
  );
}

function Comments({ post, scope, canModerate, onReport }: { post: Post; scope: Scope; canModerate: boolean; onReport: (id: string) => void }) {
  const { data, isPending } = useComments(scope, post.id);
  const add = useAddComment(scope);
  const remove = useRemoveComment(scope);
  const [text, setText] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    add.mutate({ postId: post.id, body: text.trim() }, { onSuccess: () => setText("") });
  };
  return (
    <div className="space-y-3 border-t border-border pt-3">
      {isPending ? (
        <Skeleton className="h-12" />
      ) : (
        <ul className="space-y-2">
          {data?.length === 0 && <li className="text-sm text-text-muted">No comments yet.</li>}
          {data?.map((c) => (
            <li key={c.id} className={cn("text-sm", c.status !== "visible" && "text-text-muted")}>
              <div className="flex items-start justify-between gap-2">
                <p>
                  <span className="font-medium">{c.author.name}</span>
                  {c.author.role !== "member" && <span className="text-xs text-text-muted"> · {c.author.role === "trainer" ? "Trainer" : "Staff"}</span>}
                  <span className="text-xs text-text-muted"> · {formatRelative(c.created_at)}</span>
                </p>
                <span className="flex shrink-0">
                  {c.status === "visible" && (c.is_mine || (scope === "gym" && canModerate)) && (
                    <button type="button" aria-label="Remove comment" className="p-1 text-text-muted hover:text-danger" onClick={() => remove.mutate(c.id)}>
                      <Trash2 className="size-3.5" />
                    </button>
                  )}
                  {scope === "me" && !c.is_mine && c.status === "visible" && (
                    <button type="button" aria-label="Report comment" className="p-1 text-text-muted hover:text-text" onClick={() => onReport(c.id)}>
                      <Flag className="size-3.5" />
                    </button>
                  )}
                </span>
              </div>
              {c.status === "visible" ? <p className="whitespace-pre-line">{c.body}</p> : <p className="italic">{c.status === "deleted" ? "Deleted by the author" : `Hidden by the gym${c.body ? `: “${c.body}”` : ""}`}</p>}
            </li>
          ))}
        </ul>
      )}
      {post.allow_comments && post.status === "published" && (
        <form onSubmit={submit} className="space-y-2">
          {add.error && <Alert tone="danger">{communityError(add.error)}</Alert>}
          <Textarea aria-label="Write a comment" rows={2} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder="Write a comment" />
          <div className="flex justify-end">
            <Button type="submit" size="sm" disabled={add.isPending || !text.trim()}>
              Comment
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}

function ReportDialog({ target, onClose }: { target: { type: "post" | "comment"; id: string }; onClose: () => void }) {
  const report = useReport();
  return (
    <Dialog open onClose={onClose} title={`Report this ${target.type}`} description="The gym team will review it. The author isn't told who reported it.">
      {report.isSuccess ? (
        <div className="space-y-4">
          <Alert tone="success">Thanks, the gym team will take a look.</Alert>
          <div className="flex justify-end">
            <Button onClick={onClose}>Done</Button>
          </div>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const reason = String(new FormData(e.currentTarget).get("reason") ?? "").trim();
            report.mutate({ target_type: target.type, target_id: target.id, reason });
          }}
        >
          {report.error && <Alert tone="danger">{communityError(report.error)}</Alert>}
          <Textarea name="reason" aria-label="What's wrong?" required minLength={3} maxLength={300} rows={3} placeholder="What's wrong with it?" />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={report.isPending}>
              Report
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function HideDialog({ open, postId, onClose }: { open: boolean; postId: string; onClose: () => void }) {
  const hide = useHidePost();
  return (
    <Dialog open={open} onClose={onClose} title="Remove from the feed" description="Members won't see it any more. Managers can restore it.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const reason = String(new FormData(e.currentTarget).get("reason") ?? "").trim();
          hide.mutate({ id: postId, reason }, { onSuccess: onClose });
        }}
      >
        {hide.error && <Alert tone="danger">{communityError(hide.error)}</Alert>}
        <Textarea name="reason" aria-label="Reason" required minLength={3} maxLength={200} rows={2} placeholder="Why is it being removed?" />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="destructive" disabled={hide.isPending}>
            Remove
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
