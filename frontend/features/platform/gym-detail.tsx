"use client";

import {
  ArrowLeft,
  Ban,
  LifeBuoy,
  Pencil,
  PlayCircle,
  Send,
  UserPlus,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { GymMark } from "@/components/layouts/gym-brand";
import {
  DefinitionList,
  Pagination,
  StatCard,
  Table,
  Td,
  Th,
} from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { QuoteLoader } from "@/components/states/quote-loader";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import {
  formatDate,
  formatDateTime,
  formatRelative,
  humanize,
  statusTone,
} from "@/lib/format";

import {
  cleanSlugInput,
  SLUG_PATTERN,
  startSupportSession,
  useActivity,
  useGym,
  useInviteOwner,
  useResendOwnerInvitation,
  useSetGymStatus,
  useSlugCheck,
  useUpdateGym,
  type GymDetail,
} from "./api";
import { GymSubscriptionPanel } from "@/features/billing/gym-subscription-panel";

import { GymBrandingCard } from "./gym-branding";
import { TIMEZONES } from "./gym-create-form";
import { COUNTRIES, countryByCode, CURRENCIES } from "@/lib/regions";

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.detail : "Something went wrong. Try again.";
}

export function GymDetailView({ gymId }: { gymId: string }) {
  const { data: gym, error, isPending, refetch } = useGym(gymId);
  const [dialog, setDialog] = useState<
    null | "edit" | "status" | "owner" | "support"
  >(null);

  if (isPending) {
    return <QuoteLoader label="Loading gym" className="min-h-96" />;
  }
  if (error) {
    return (
      <ErrorState
        error={error}
        title="Couldn't load this gym"
        onRetry={() => void refetch()}
      />
    );
  }

  const suspended = gym.status === "suspended";
  const close = () => setDialog(null);

  return (
    <div className="space-y-6">
      <Link
        href="/platform/gyms"
        className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline"
      >
        <ArrowLeft aria-hidden className="size-4" /> Gyms
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <GymMark
              name={gym.name}
              logoUrl={gym.logo_url}
              brandColor={gym.brand_color}
              size="md"
            />
            <h1 className="text-2xl font-bold leading-8">{gym.name}</h1>
            <Badge tone={statusTone(gym.status)}>{humanize(gym.status)}</Badge>
          </div>
          <p className="text-sm text-text-muted">
            {gym.slug} · registered {formatDate(gym.created_at)}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => setDialog("edit")}>
            <Pencil aria-hidden /> Edit
          </Button>
          <Button variant="secondary" onClick={() => setDialog("support")}>
            <LifeBuoy aria-hidden /> Support session
          </Button>
          <Button
            variant={suspended ? "accent" : "destructive"}
            onClick={() => setDialog("status")}
          >
            {suspended ? <PlayCircle aria-hidden /> : <Ban aria-hidden />}{" "}
            {suspended ? "Reactivate" : "Suspend"}
          </Button>
        </div>
      </div>

      {suspended && (
        <Alert tone="danger">
          Suspended {formatDateTime(gym.status_changed_at)}: {gym.status_reason}
          . Members and trainers can&apos;t sign in; owners and staff have
          read-only access.
        </Alert>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Active members" value={gym.member_count} />
        <StatCard label="Staff" value={gym.staff_count} />
        <StatCard label="Trainers" value={gym.trainer_count} />
        <StatCard label="Active branches" value={gym.branch_count} />
      </div>

      <GymBrandingCard gym={gym} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Profile</CardTitle>
          </CardHeader>
          <CardContent>
            <DefinitionList
              items={[
                ["Legal name", gym.legal_name],
                ["Time zone", gym.timezone],
                [
                  "Country / currency",
                  `${countryByCode(gym.country)?.name ?? gym.country} · ${gym.currency}`,
                ],
                ["Contact name", gym.contact_name],
                ["Contact email", gym.contact_email],
                ["Contact phone", gym.contact_phone],
                ["Date format", gym.settings.date_format],
              ]}
            />
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-start justify-between">
            <div>
              <CardTitle>Owners</CardTitle>
              <CardDescription>
                People with full access to this gym.
              </CardDescription>
            </div>
            {gym.pending_owner_invitations.length === 0 && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setDialog("owner")}
              >
                <UserPlus aria-hidden />{" "}
                {gym.owners.length ? "Add another owner" : "Invite owner"}
              </Button>
            )}
          </CardHeader>
          <CardContent className="space-y-3">
            {gym.owners.length === 0 &&
              gym.pending_owner_invitations.length === 0 && (
                <p className="text-sm text-text-muted">
                  No owner yet. Invite one so the gym can be managed.
                </p>
              )}
            <ul className="divide-y divide-border">
              {gym.owners.map((o) => (
                <li
                  key={o.user_id}
                  className="flex items-center justify-between gap-3 py-2 text-sm"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium">{o.full_name}</p>
                    <p className="truncate text-xs text-text-muted">
                      {o.email}
                    </p>
                  </div>
                  <span className="text-xs text-text-muted">
                    {o.last_login_at
                      ? `Last sign-in ${formatRelative(o.last_login_at)}`
                      : "Never signed in"}
                  </span>
                </li>
              ))}
              {gym.pending_owner_invitations.map((i) => (
                <li
                  key={i.id}
                  className="flex items-center justify-between gap-3 py-2 text-sm"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium">{i.full_name}</p>
                    <p className="truncate text-xs text-text-muted">
                      {i.email}
                      {i.phone ? ` · ${i.phone}` : ""}
                    </p>
                  </div>
                  <PendingInviteActions gymId={gym.id} invitation={i} />
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Branches</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="divide-y divide-border">
              {gym.branches.map((b) => (
                <li
                  key={b.id}
                  className="flex items-center justify-between py-2 text-sm"
                >
                  <span>
                    <span className="font-medium">{b.name}</span>{" "}
                    <span className="text-text-muted">· {b.code}</span>
                    {b.city && (
                      <span className="text-text-muted"> · {b.city}</span>
                    )}
                  </span>
                  <Badge tone={statusTone(b.status)}>
                    {humanize(b.status)}
                  </Badge>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Support sessions</CardTitle>
            <CardDescription>
              Every platform access to this gym, with its reason.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {gym.support_sessions.length === 0 ? (
              <p className="text-sm text-text-muted">No support sessions.</p>
            ) : (
              <ul className="divide-y divide-border">
                {gym.support_sessions.map((s) => (
                  <li key={s.id} className="space-y-0.5 py-2 text-sm">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium">{s.admin_name}</span>
                      <Badge tone={s.mode === "write" ? "warning" : "neutral"}>
                        {s.mode}
                      </Badge>
                    </div>
                    <p className="text-text-muted">{s.reason}</p>
                    <p className="text-xs text-text-muted">
                      {formatDateTime(s.created_at)} ·{" "}
                      {s.ended_at
                        ? `ended (${humanize(s.end_reason ?? "ended")})`
                        : new Date(s.expires_at) < new Date()
                          ? "expired"
                          : "open"}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>

      <GymSubscriptionPanel gymId={gymId} />

      <GymActivity gymId={gymId} />

      <EditGymDialog open={dialog === "edit"} onClose={close} gym={gym} />
      <StatusDialog open={dialog === "status"} onClose={close} gym={gym} />
      <InviteOwnerDialog
        open={dialog === "owner"}
        onClose={close}
        gymId={gymId}
        defaults={
          gym.owners.length === 0
            ? {
                full_name: gym.contact_name ?? gym.owner_name ?? "",
                email: gym.contact_email ?? gym.owner_email ?? "",
                phone: gym.contact_phone ?? "",
              }
            : undefined
        }
      />
      <SupportDialog open={dialog === "support"} onClose={close} gym={gym} />
    </div>
  );
}

function GymActivity({ gymId }: { gymId: string }) {
  const [page, setPage] = useState(1);
  const { data, error, isPending } = useActivity({ gymId, page });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Activity</CardTitle>
        <CardDescription>
          Audit log for this gym (sign-ins, invitations, changes).
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {isPending ? (
          <QuoteLoader label="Loading activity" className="min-h-48 border-0" />
        ) : error ? (
          <ErrorState error={error} title="Couldn't load activity" />
        ) : data.items.length === 0 ? (
          <p className="text-sm text-text-muted">No activity yet.</p>
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>When</Th>
                  <Th>Action</Th>
                  <Th>By</Th>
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
                    <Td>{a.actor_name ?? "—"}</Td>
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
      </CardContent>
    </Card>
  );
}

function EditGymDialog({
  open,
  onClose,
  gym,
}: {
  open: boolean;
  onClose: () => void;
  gym: GymDetail;
}) {
  const update = useUpdateGym(gym.id);
  const [slug, setSlug] = useState(gym.slug);
  const slugCheck = useSlugCheck(slug, gym.id);
  const slugInvalid =
    slug.length > 0 && (slug.length < 2 || !SLUG_PATTERN.test(slug));
  const slugTaken = slugCheck.available === false;
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (slugInvalid || slugTaken) return;
    const f = new FormData(e.currentTarget);
    const text = (k: string) => String(f.get(k) ?? "").trim();
    update.mutate(
      {
        name: text("name"),
        slug: text("slug"),
        legal_name: text("legal_name") || null,
        timezone: text("timezone"),
        country: text("country"),
        currency: text("currency"),
        contact_name: text("contact_name") || null,
        contact_email: text("contact_email") || null,
        contact_phone: text("contact_phone") || null,
        settings: {
          date_format: text(
            "date_format",
          ) as GymDetail["settings"]["date_format"],
        },
      },
      { onSuccess: onClose },
    );
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Edit gym"
      description="Changes are audited."
    >
      <form onSubmit={submit} className="space-y-4">
        {update.error && <Alert tone="danger">{errorText(update.error)}</Alert>}
        <FormField
          label="Name"
          name="name"
          defaultValue={gym.name}
          required
          minLength={2}
        />
        <FormField
          label="Web address"
          name="slug"
          value={slug}
          onChange={(e) => setSlug(cleanSlugInput(e.target.value))}
          required
          autoComplete="off"
          spellCheck={false}
          error={
            slugInvalid
              ? "Use lowercase letters and numbers, with single - or _ between words"
              : slugTaken
                ? slugCheck.message
                : undefined
          }
          hint={
            slug === gym.slug
              ? "Lowercase letters, numbers, - and _ only."
              : slugCheck.checking
                ? "Checking…"
                : slugCheck.available
                  ? `“${slug}” is available`
                  : "Lowercase letters, numbers, - and _ only."
          }
        />
        <FormField
          label="Legal name"
          name="legal_name"
          defaultValue={gym.legal_name ?? ""}
          required
          minLength={2}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Country">
            {(id) => (
              <Select id={id} name="country" defaultValue={gym.country}>
                {!countryByCode(gym.country) && (
                  <option value={gym.country}>{gym.country}</option>
                )}
                {COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Currency">
            {(id) => (
              <Select id={id} name="currency" defaultValue={gym.currency}>
                {!CURRENCIES.some((c) => c.code === gym.currency) && (
                  <option value={gym.currency}>{gym.currency}</option>
                )}
                {CURRENCIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label="Time zone">
          {(id) => (
            <Select id={id} name="timezone" defaultValue={gym.timezone}>
              {[...new Set([gym.timezone, ...TIMEZONES])].map((tz) => (
                <option key={tz}>{tz}</option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Date format">
          {(id) => (
            <Select
              id={id}
              name="date_format"
              defaultValue={gym.settings.date_format}
            >
              <option>DD/MM/YYYY</option>
              <option>MM/DD/YYYY</option>
              <option>YYYY-MM-DD</option>
            </Select>
          )}
        </Field>
        <FormField
          label="Contact name"
          name="contact_name"
          defaultValue={gym.contact_name ?? ""}
          required
        />
        <FormField
          label="Contact email"
          name="contact_email"
          type="email"
          defaultValue={gym.contact_email ?? ""}
          required
        />
        <FormField
          label="Contact phone"
          name="contact_phone"
          type="tel"
          defaultValue={gym.contact_phone ?? ""}
          required
        />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            disabled={update.isPending || slugInvalid || slugTaken}
          >
            {update.isPending ? "Saving…" : "Save changes"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function StatusDialog({
  open,
  onClose,
  gym,
}: {
  open: boolean;
  onClose: () => void;
  gym: GymDetail;
}) {
  const setStatus = useSetGymStatus(gym.id);
  const suspend = gym.status !== "suspended";
  const [reason, setReason] = useState("");
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={suspend ? `Suspend ${gym.name}?` : `Reactivate ${gym.name}?`}
      description={
        suspend
          ? "Members and trainers are signed out on their next request and can't sign in. Owners and staff keep read-only access to pay and export."
          : "Everyone regains normal access immediately."
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setStatus.mutate(
            { suspend, reason: reason.trim() },
            {
              onSuccess: () => {
                setReason("");
                onClose();
              },
            },
          );
        }}
        className="space-y-4"
      >
        {setStatus.error && (
          <Alert tone="danger">{errorText(setStatus.error)}</Alert>
        )}
        <Field label="Reason (recorded in the audit log)">
          {(id) => (
            <Textarea
              id={id}
              required
              minLength={3}
              maxLength={500}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          )}
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant={suspend ? "destructive" : "accent"}
            disabled={setStatus.isPending || reason.trim().length < 3}
          >
            {setStatus.isPending
              ? "Saving…"
              : suspend
                ? "Suspend gym"
                : "Reactivate gym"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function InviteOwnerDialog({
  open,
  onClose,
  gymId,
  defaults,
}: {
  open: boolean;
  onClose: () => void;
  gymId: string;
  /** The registered owner/contact, pre-filled so the invitation goes to them by default. */
  defaults?: { full_name: string; email: string; phone: string };
}) {
  const invite = useInviteOwner(gymId);
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Invite an owner"
      description="Re-inviting an email replaces its previous link."
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          invite.mutate(
            {
              full_name: String(f.get("full_name")).trim(),
              email: String(f.get("email")).trim(),
              phone: String(f.get("phone")).trim(),
            },
            { onSuccess: onClose },
          );
        }}
        className="space-y-4"
      >
        {invite.error && <Alert tone="danger">{errorText(invite.error)}</Alert>}
        {defaults && (
          <p className="text-sm text-text-muted">
            Filled in from the gym&apos;s registration. Change the email if the
            owner can&apos;t reach that inbox.
          </p>
        )}
        <FormField
          label="Full name"
          name="full_name"
          defaultValue={defaults?.full_name}
          required
        />
        <FormField
          label="Email"
          name="email"
          type="email"
          defaultValue={defaults?.email}
          required
        />
        <FormField
          label="Phone"
          name="phone"
          type="tel"
          placeholder="+91 98765 43210"
          defaultValue={defaults?.phone}
          required
        />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={invite.isPending}>
            {invite.isPending ? "Sending…" : "Send invitation"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function SupportDialog({
  open,
  onClose,
  gym,
}: {
  open: boolean;
  onClose: () => void;
  gym: GymDetail;
}) {
  const { adoptTokens } = useAuth();
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Open ${gym.name} as support`}
      description="Time-boxed access to the gym console. The reason, every action and the session itself are audited and visible to the platform."
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          setPending(true);
          setError("");
          try {
            const tokens = await startSupportSession(gym.id, {
              reason: String(f.get("reason")).trim(),
              mode: f.get("mode") === "write" ? "write" : "read",
              minutes: Number(f.get("minutes")),
            });
            await adoptTokens(tokens);
            router.push("/gym");
          } catch (err) {
            setError(errorText(err));
            setPending(false);
          }
        }}
        className="space-y-4"
      >
        {error && <Alert tone="danger">{error}</Alert>}
        <Field
          label="Reason"
          hint="At least 10 characters, e.g. the ticket number and what you're checking."
        >
          {(id, d) => (
            <Textarea
              id={id}
              aria-describedby={d}
              name="reason"
              required
              minLength={10}
              maxLength={500}
            />
          )}
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Access">
            {(id) => (
              <Select id={id} name="mode" defaultValue="read">
                <option value="read">Read only</option>
                <option value="write">Read and write</option>
              </Select>
            )}
          </Field>
          <Field label="Duration">
            {(id) => (
              <Select id={id} name="minutes" defaultValue="30">
                <option value="15">15 minutes</option>
                <option value="30">30 minutes</option>
                <option value="60">60 minutes</option>
              </Select>
            )}
          </Field>
        </div>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={pending}>
            <LifeBuoy aria-hidden />{" "}
            {pending ? "Opening…" : "Start support session"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function PendingInviteActions({
  gymId,
  invitation,
}: {
  gymId: string;
  invitation: GymDetail["pending_owner_invitations"][number];
}) {
  const resend = useResendOwnerInvitation(gymId);
  const [editing, setEditing] = useState(false);
  const expired = new Date(invitation.expires_at) < new Date();
  return (
    <div className="flex shrink-0 flex-col items-end gap-1.5">
      <Badge tone={expired ? "warning" : "info"}>
        {expired
          ? "Invite expired"
          : `Invited ${formatRelative(invitation.created_at)}`}
      </Badge>
      <div className="flex gap-1">
        <Button
          size="sm"
          variant="secondary"
          disabled={resend.isPending}
          onClick={() => resend.mutate({ invitationId: invitation.id })}
        >
          <Send aria-hidden /> {resend.isPending ? "Sending…" : "Resend"}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
          <Pencil aria-hidden /> Change email
        </Button>
      </div>
      {resend.isSuccess && !editing && (
        <p className="text-xs font-medium text-success">
          Sent to {resend.data.email}
        </p>
      )}
      {resend.error && !editing && (
        <p className="text-xs text-danger">{errorText(resend.error)}</p>
      )}
      <Dialog
        open={editing}
        onClose={() => setEditing(false)}
        title="Send the invitation to another email"
        description={`For ${invitation.full_name}. The old link stops working.`}
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const email = String(
              new FormData(e.currentTarget).get("email"),
            ).trim();
            resend.mutate(
              { invitationId: invitation.id, email },
              { onSuccess: () => setEditing(false) },
            );
          }}
        >
          {resend.error && (
            <Alert tone="danger">{errorText(resend.error)}</Alert>
          )}
          <FormField
            label="New email"
            name="email"
            type="email"
            defaultValue={invitation.email}
            required
            autoFocus
          />
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setEditing(false)}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={resend.isPending}>
              {resend.isPending ? "Sending…" : "Send invitation"}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
