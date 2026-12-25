"use client";

import { ImageUp, MapPin, Pencil, Plus, Trash2 } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";

import { DefinitionList, PageHeader } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { TIMEZONES } from "@/features/platform/gym-create-form";
import { formatDateTime, humanize, statusTone } from "@/lib/format";

import {
  useBranches,
  useGymProfile,
  useRemoveLogo,
  useSaveBranch,
  useUpdateSettings,
  useSupportSessions,
  useUpdateProfile,
  useUploadLogo,
  type Branch,
  type GymProfile,
} from "./api";
import { OpeningHoursEditor, type Hours } from "./opening-hours";

const LOGO_TYPES = "image/png,image/jpeg,image/webp";
const errorText = (e: unknown) => (e instanceof ApiError ? e.detail : "Something went wrong. Try again.");

export function GymSettingsView() {
  const { me } = useAuth();
  const can = (key: string) => me?.permissions.includes(key) ?? false;
  const profile = useGymProfile();
  const readOnly = me?.gym?.status === "suspended" || me?.gym?.status === "expired" || (me?.support != null && me.support.mode === "read");

  return (
    <div className="space-y-6">
      <PageHeader title="Settings" description="Gym profile, branding, branches and preferences." />
      {readOnly && <Alert tone="info">This gym is read-only right now, so changes are disabled.</Alert>}
      {profile.isPending ? (
        <Skeleton className="h-48" />
      ) : profile.error ? (
        <ErrorState error={profile.error} title="Couldn't load the gym profile" onRetry={() => void profile.refetch()} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <ProfileCard profile={profile.data} canManage={can("gym.manage") && !readOnly} />
          {can("gym.manage") && <PreferencesCard profile={profile.data} disabled={readOnly} />}
        </div>
      )}
      {can("branches.read") && <BranchesCard canManage={can("branches.manage") && !readOnly} />}
      {can("gym.manage") && <SupportAccessCard />}
    </div>
  );
}

function SupportAccessCard() {
  const { data, error, isPending } = useSupportSessions(true);
  return (
    <Card>
      <CardHeader>
        <CardTitle>FitnessOS support access</CardTitle>
        <CardDescription>Every time FitnessOS support opened your gym, why, and for how long. Their actions are in your activity log.</CardDescription>
      </CardHeader>
      <CardContent>
        {isPending ? (
          <Skeleton className="h-20" />
        ) : error ? (
          <ErrorState error={error} title="Couldn't load support access" />
        ) : data.length === 0 ? (
          <p className="text-sm text-text-muted">Support has never accessed this gym.</p>
        ) : (
          <ul className="divide-y divide-border">
            {data.map((s) => (
              <li key={s.id} className="space-y-0.5 py-2 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{s.admin_name}</span>
                  <Badge tone={s.mode === "write" ? "warning" : "neutral"}>{s.mode === "write" ? "Read & write" : "Read only"}</Badge>
                </div>
                <p className="text-text-muted">{s.reason}</p>
                <p className="text-xs text-text-muted">
                  {formatDateTime(s.created_at)} · {s.ended_at ? `ended ${formatDateTime(s.ended_at)}` : `until ${formatDateTime(s.expires_at)}`}
                </p>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function ProfileDialog({ open, onClose, profile }: { open: boolean; onClose: () => void; profile: GymProfile }) {
  const update = useUpdateProfile();
  const close = () => {
    update.reset();
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} title="Edit gym profile" description="Shown to your members and on receipts.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const t = (k: string) => String(f.get(k) ?? "").trim();
          update.mutate(
            {
              name: t("name"),
              legal_name: t("legal_name") || null,
              timezone: t("timezone"),
              contact_email: t("contact_email") || null,
              contact_phone: t("contact_phone") || null,
              about: t("about") || null,
              website: t("website") || null,
              brand_color: t("brand_color") || null,
            },
            { onSuccess: close },
          );
        }}
      >
        {update.error && <Alert tone="danger">{errorText(update.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Gym name" name="name" required minLength={2} defaultValue={profile.name} />
          <FormField label="Legal name" name="legal_name" defaultValue={profile.legal_name ?? ""} />
          <FormField label="Contact email" name="contact_email" type="email" defaultValue={profile.contact_email ?? ""} />
          <FormField label="Contact phone" name="contact_phone" type="tel" defaultValue={profile.contact_phone ?? ""} />
          <FormField label="Website" name="website" type="url" placeholder="https://" pattern="https://.+" defaultValue={profile.website ?? ""} />
          <Field label="Time zone">
            {(id) => (
              <Select id={id} name="timezone" defaultValue={profile.timezone}>
                {[...new Set([profile.timezone, ...TIMEZONES])].map((tz) => (
                  <option key={tz}>{tz}</option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label="About the gym" hint="Up to 1,000 characters. Shown in the member app.">
          {(id, d) => <Textarea id={id} aria-describedby={d} name="about" maxLength={1000} defaultValue={profile.about ?? ""} />}
        </Field>
        <Field label="Brand colour" hint="Used as an accent in your member app header.">
          {(id, d) => (
            <input
              id={id}
              aria-describedby={d}
              type="color"
              name="brand_color"
              defaultValue={profile.brand_color ?? "#4d7c0f"}
              className="h-10 w-20 cursor-pointer rounded-md border border-border bg-surface"
            />
          )}
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={update.isPending}>
            {update.isPending ? "Saving…" : "Save profile"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function ProfileCard({ profile, canManage }: { profile: GymProfile; canManage: boolean }) {
  const upload = useUploadLogo();
  const remove = useRemoveLogo();
  const input = useRef<HTMLInputElement>(null);
  const [localError, setLocalError] = useState("");
  const [editing, setEditing] = useState(false);
  const error = localError || (upload.error ? errorText(upload.error) : remove.error ? errorText(remove.error) : "");

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-2">
        <div>
          <CardTitle>Profile</CardTitle>
          <CardDescription>Your gym&apos;s public details. Country and currency are set by FitnessOS.</CardDescription>
        </div>
        {canManage && (
          <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>
            <Pencil aria-hidden /> Edit
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="flex items-center gap-4">
          <div className="flex size-20 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border bg-surface-muted">
            {profile.logo_url ? (
              // eslint-disable-next-line @next/next/no-img-element -- short-lived presigned URL, not optimisable
              <img src={profile.logo_url} alt={`${profile.name} logo`} className="size-full object-contain" />
            ) : (
              <span className="font-display text-2xl font-extrabold text-text-muted">{profile.name.slice(0, 1)}</span>
            )}
          </div>
          {canManage && (
            <div className="space-y-2">
              <input
                ref={input}
                type="file"
                accept={LOGO_TYPES}
                className="sr-only"
                aria-label="Choose logo file"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  setLocalError("");
                  if (!file) return;
                  if (!LOGO_TYPES.split(",").includes(file.type)) return setLocalError("Use a PNG, JPEG or WebP image.");
                  if (file.size > 2 * 1024 * 1024) return setLocalError("The logo must be 2 MB or smaller.");
                  upload.mutate(file);
                }}
              />
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" disabled={upload.isPending} onClick={() => input.current?.click()}>
                  <ImageUp aria-hidden /> {upload.isPending ? "Uploading…" : profile.logo_url ? "Replace logo" : "Upload logo"}
                </Button>
                {profile.logo_file_id && (
                  <Button size="sm" variant="ghost" disabled={remove.isPending} onClick={() => remove.mutate()}>
                    <Trash2 aria-hidden /> Remove
                  </Button>
                )}
              </div>
              <p className="text-xs text-text-muted">PNG, JPEG or WebP, up to 2 MB. Square works best.</p>
            </div>
          )}
        </div>
        {error && <Alert tone="danger">{error}</Alert>}
        <DefinitionList
          items={[
            ["Name", profile.name],
            ["Legal name", profile.legal_name],
            ["Time zone", profile.timezone],
            ["Country / currency", `${profile.country} · ${profile.currency}`],
            ["Contact email", profile.contact_email],
            ["Contact phone", profile.contact_phone],
            ["Website", profile.website],
            [
              "Brand colour",
              profile.brand_color ? (
                <span className="inline-flex items-center gap-2">
                  <span aria-hidden className="size-3 rounded-full border border-border" style={{ background: profile.brand_color }} />
                  {profile.brand_color}
                </span>
              ) : null,
            ],
          ]}
        />
        {profile.about && <p className="text-sm text-text-muted">{profile.about}</p>}
      </CardContent>
      <ProfileDialog open={editing} onClose={() => setEditing(false)} profile={profile} />
    </Card>
  );
}

function PreferencesCard({ profile, disabled }: { profile: GymProfile; disabled: boolean }) {
  const update = useUpdateSettings();
  const s = profile.settings;
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    update.mutate({
      week_starts_on: f.get("week_starts_on") as "mon" | "sun",
      date_format: f.get("date_format") as typeof s.date_format,
      bmi_asian_cutoffs: f.get("bmi_asian_cutoffs") === "on",
      attendance_duplicate_window_minutes: Number(f.get("attendance_duplicate_window_minutes")),
      attendance_assumed_visit_minutes: Number(f.get("attendance_assumed_visit_minutes")),
      raw_event_retention_days: Number(f.get("raw_event_retention_days")),
      member_ai_plans: f.get("member_ai_plans") as typeof s.member_ai_plans,
    });
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>Preferences</CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-4">
          {update.error && <Alert tone="danger">{errorText(update.error)}</Alert>}
          {update.isSuccess && <Alert tone="success">Preferences saved.</Alert>}
          <fieldset disabled={disabled} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Week starts on">
                {(id) => (
                  <Select id={id} name="week_starts_on" defaultValue={s.week_starts_on}>
                    <option value="mon">Monday</option>
                    <option value="sun">Sunday</option>
                  </Select>
                )}
              </Field>
              <Field label="Date format">
                {(id) => (
                  <Select id={id} name="date_format" defaultValue={s.date_format}>
                    <option>DD/MM/YYYY</option>
                    <option>MM/DD/YYYY</option>
                    <option>YYYY-MM-DD</option>
                  </Select>
                )}
              </Field>
            </div>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" name="bmi_asian_cutoffs" defaultChecked={s.bmi_asian_cutoffs} className="mt-0.5 size-4 accent-lime-strong" />
              <span>
                Show WHO Asian BMI cut-offs alongside the standard ones
                <span className="block text-xs text-text-muted">Recommended for South Asian members (overweight risk from 23).</span>
              </span>
            </label>
            <Field
              label="Personal plans for new members"
              hint="When a member first opens the app, they answer a few questions and get a workout and meal plan generated from their goals."
            >
              {(id, d) => (
                <Select id={id} aria-describedby={d} name="member_ai_plans" defaultValue={s.member_ai_plans}>
                  <option value="auto_publish">Give members their plans straight away</option>
                  <option value="trainer_review">Hold plans for a trainer to review first</option>
                  <option value="off">Off</option>
                </Select>
              )}
            </Field>
            <fieldset className="space-y-3 border-t border-border pt-4">
              <legend className="pt-4 text-sm font-semibold">Attendance</legend>
              <div className="grid gap-4 sm:grid-cols-3">
                <FormField
                  label="Repeat punch window (min)"
                  name="attendance_duplicate_window_minutes"
                  type="number"
                  min={1}
                  max={240}
                  required
                  defaultValue={s.attendance_duplicate_window_minutes}
                  hint="Punches this close together count as one visit."
                />
                <FormField
                  label="Typical visit length (min)"
                  name="attendance_assumed_visit_minutes"
                  type="number"
                  min={15}
                  max={240}
                  required
                  defaultValue={s.attendance_assumed_visit_minutes}
                  hint="Used to estimate how many are in the gym when devices record entry only. Changing it recalculates peak hours."
                />
                <FormField
                  label="Keep raw punches (days)"
                  name="raw_event_retention_days"
                  type="number"
                  min={30}
                  max={730}
                  required
                  defaultValue={s.raw_event_retention_days}
                  hint="Check-ins are kept; raw device punches are deleted after this."
                />
              </div>
            </fieldset>
            <div className="flex justify-end">
              <Button type="submit" disabled={update.isPending}>
                {update.isPending ? "Saving…" : "Save preferences"}
              </Button>
            </div>
          </fieldset>
        </form>
      </CardContent>
    </Card>
  );
}

function BranchesCard({ canManage }: { canManage: boolean }) {
  const { data, error, isPending, refetch } = useBranches();
  const [editing, setEditing] = useState<Branch | "new" | null>(null);
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between">
        <div>
          <CardTitle>Branches</CardTitle>
          <CardDescription>Locations of this gym. Members, devices and staff can be scoped to a branch.</CardDescription>
        </div>
        {canManage && (
          <Button size="sm" onClick={() => setEditing("new")}>
            <Plus aria-hidden /> Add branch
          </Button>
        )}
      </CardHeader>
      <CardContent>
        {isPending ? (
          <Skeleton className="h-24" />
        ) : error ? (
          <ErrorState error={error} title="Couldn't load branches" onRetry={() => void refetch()} />
        ) : (
          <ul className="divide-y divide-border">
            {data.map((b) => (
              <li key={b.id} className="flex items-center justify-between gap-3 py-3">
                <div className="flex min-w-0 items-start gap-3">
                  <MapPin aria-hidden className="mt-0.5 size-4 shrink-0 text-text-muted" />
                  <div className="min-w-0">
                    <p className="font-medium">
                      {b.name} <span className="text-sm font-normal text-text-muted">· {b.code}</span>
                    </p>
                    <p className="truncate text-sm text-text-muted">
                      {[b.address_line1, b.city, b.state].filter(Boolean).join(", ") || "No address yet"}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={statusTone(b.status)}>{humanize(b.status)}</Badge>
                  {canManage && (
                    <Button size="icon" variant="ghost" aria-label={`Edit ${b.name}`} onClick={() => setEditing(b)}>
                      <Pencil />
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
      <BranchDialog branch={editing} onClose={() => setEditing(null)} />
    </Card>
  );
}

function BranchDialog({ branch, onClose }: { branch: Branch | "new" | null; onClose: () => void }) {
  const save = useSaveBranch();
  const isNew = branch === "new";
  const b = branch && branch !== "new" ? branch : null;
  const [hours, setHours] = useState<Hours | null>(null);

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const t = (k: string) => String(f.get(k) ?? "").trim() || null;
    const fields = {
      address_line1: t("address_line1"),
      address_line2: t("address_line2"),
      city: t("city"),
      state: t("state"),
      postal_code: t("postal_code"),
      phone: t("phone"),
      opening_hours: (hours ?? b?.opening_hours ?? {}) as Hours,
    };
    const onSuccess = () => {
      save.reset();
      setHours(null);
      onClose();
    };
    if (isNew) {
      save.mutate({ create: { name: t("name") ?? "", code: (t("code") ?? "").toUpperCase(), ...fields } }, { onSuccess });
    } else if (b) {
      save.mutate(
        { id: b.id, update: { name: t("name"), status: f.get("status") as "active" | "inactive", ...fields } },
        { onSuccess },
      );
    }
  };

  return (
    <Dialog
      open={branch !== null}
      onClose={() => {
        save.reset();
        setHours(null);
        onClose();
      }}
      title={isNew ? "Add branch" : `Edit ${b?.name ?? "branch"}`}
      className="max-w-2xl"
    >
      <form key={b?.id ?? "new"} onSubmit={submit} className="space-y-4">
        {save.error && <Alert tone="danger">{errorText(save.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Name" name="name" required defaultValue={b?.name} />
          {isNew ? (
            <FormField label="Code" name="code" required maxLength={16} pattern="[A-Za-z0-9][A-Za-z0-9-]{0,15}" hint="Short ID, e.g. ANDHERI" />
          ) : (
            <Field label="Status">
              {(id) => (
                <Select id={id} name="status" defaultValue={b?.status}>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </Select>
              )}
            </Field>
          )}
        </div>
        <FormField label="Address" name="address_line1" defaultValue={b?.address_line1 ?? ""} />
        <FormField label="Address line 2" name="address_line2" defaultValue={b?.address_line2 ?? ""} />
        <div className="grid gap-4 sm:grid-cols-3">
          <FormField label="City" name="city" defaultValue={b?.city ?? ""} />
          <FormField label="State" name="state" defaultValue={b?.state ?? ""} />
          <FormField label="PIN code" name="postal_code" defaultValue={b?.postal_code ?? ""} />
        </div>
        <FormField label="Phone" name="phone" type="tel" defaultValue={b?.phone ?? ""} />
        <OpeningHoursEditor value={(b?.opening_hours ?? {}) as Hours} onChange={setHours} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? "Saving…" : isNew ? "Add branch" : "Save branch"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
