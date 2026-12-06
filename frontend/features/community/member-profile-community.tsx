"use client";

import { Plus } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { isoToday } from "@/features/attendance/api";
import { formatDate, humanize } from "@/lib/format";

import { ACHIEVEMENT_STATE, communityError, useAchievementConsent, useMyAchievements, usePrivacy, useSubmitAchievement, useUpdatePrivacy } from "./api";
import { CATEGORIES } from "./achievements-view";

/** Profile → Privacy. Hidden entirely when the gym's plan has no community feature. */
export function PrivacyCard() {
  const { data, error } = usePrivacy();
  const update = useUpdatePrivacy();
  if (error || !data) return null;
  const toggle = (key: "show_birthday" | "show_in_leaderboards", label: string, hint: string) => (
    <label className="flex items-start justify-between gap-3 py-2">
      <span>
        <span className="block text-sm font-medium">{label}</span>
        <span className="block text-xs text-text-muted">{hint}</span>
      </span>
      <input
        type="checkbox"
        role="switch"
        className="mt-1 size-5 accent-lime"
        checked={data[key]}
        disabled={update.isPending}
        onChange={(e) => update.mutate({ [key]: e.target.checked })}
      />
    </label>
  );
  return (
    <section aria-labelledby="privacy" className="space-y-1">
      <h2 id="privacy" className="font-semibold">
        Privacy
      </h2>
      {update.error && <Alert tone="danger">{communityError(update.error)}</Alert>}
      <div className="divide-y divide-border rounded-lg border border-border px-3">
        {toggle("show_birthday", "Show my birthday", "Other members see a birthday greeting with your first name, never your age or year.")}
        {toggle("show_in_leaderboards", "Appear on leaderboards", "Shows your first name, last initial and score. You still see your own score if you turn this off.")}
      </div>
    </section>
  );
}

export function MyAchievements() {
  const { data, error } = useMyAchievements();
  const consent = useAchievementConsent();
  const [adding, setAdding] = useState(false);
  if (error || !data) return null;
  return (
    <section aria-labelledby="achievements" className="space-y-2">
      <div className="flex items-center justify-between">
        <h2 id="achievements" className="font-semibold">
          My achievements
        </h2>
        <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>
          <Plus aria-hidden /> Share one
        </Button>
      </div>
      {consent.error && <Alert tone="danger">{communityError(consent.error)}</Alert>}
      {data.length === 0 ? (
        <p className="text-sm text-text-muted">Hit a goal? Share it; the gym approves it before it goes on the Wall of Fame.</p>
      ) : (
        <ul className="space-y-2">
          {data.map((a) => (
            <li key={a.id} className="space-y-2 rounded-lg border border-border p-3 text-sm">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-medium">{a.title}</p>
                  <p className="text-xs text-text-muted">
                    {formatDate(a.achieved_on)} · {humanize(a.category)}
                  </p>
                </div>
                <Badge tone={ACHIEVEMENT_STATE[a.state].tone}>{a.state === "awaiting_consent" ? "Needs your OK" : ACHIEVEMENT_STATE[a.state].label}</Badge>
              </div>
              {a.state === "awaiting_consent" && (
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs text-text-muted">The gym wants to celebrate this on the Wall of Fame.</p>
                  <Button size="sm" disabled={consent.isPending} onClick={() => consent.mutate({ id: a.id, consent: true })}>
                    Show it
                  </Button>
                </div>
              )}
              {(a.state === "public" || a.state === "awaiting_approval") && (
                <Button size="sm" variant="ghost" disabled={consent.isPending} onClick={() => consent.mutate({ id: a.id, consent: false })}>
                  {a.state === "public" ? "Take it down" : "Withdraw"}
                </Button>
              )}
              {a.state === "withdrawn" && a.approval_status !== "rejected" && (
                <Button size="sm" variant="ghost" disabled={consent.isPending} onClick={() => consent.mutate({ id: a.id, consent: true })}>
                  Show it again
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      <SubmitDialog open={adding} onClose={() => setAdding(false)} />
    </section>
  );
}

function SubmitDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const submit = useSubmitAchievement();
  const close = () => {
    submit.reset();
    onClose();
  };
  const onSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    submit.mutate(
      {
        title: String(f.get("title") ?? "").trim(),
        description: String(f.get("description") ?? "").trim() || null,
        category: f.get("category") as (typeof CATEGORIES)[number],
        achieved_on: String(f.get("achieved_on")),
        consent: f.get("consent") === "on",
      },
      { onSuccess: close },
    );
  };
  return (
    <Dialog open={open} onClose={close} title="Share an achievement" description="The gym reviews it before it appears on the Wall of Fame.">
      <form onSubmit={onSubmit} className="space-y-4">
        {submit.error && <Alert tone="danger">{communityError(submit.error)}</Alert>}
        <Field label="What did you achieve?">{(id) => <Input id={id} name="title" required minLength={2} maxLength={120} placeholder="First pull-up" />}</Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Category">
            {(id) => (
              <Select id={id} name="category" defaultValue="milestone">
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {humanize(c)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Date">{(id) => <Input id={id} name="achieved_on" type="date" required max={isoToday()} defaultValue={isoToday()} />}</Field>
        </div>
        <Field label="Story (optional)">{(id) => <Textarea id={id} name="description" rows={3} maxLength={1000} />}</Field>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" name="consent" required className="mt-0.5 size-4 accent-lime" />
          <span>Other members can see this with my first name and last initial. I can take it down any time.</span>
        </label>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={submit.isPending}>
            Send for review
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
