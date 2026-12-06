"use client";

import { RotateCcw } from "lucide-react";
import { useState, type FormEvent } from "react";

import { PageHeader, Pagination, StatCard, Table, Td, Th } from "@/components/data/data";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTime, humanize } from "@/lib/format";
import { cn } from "@/lib/utils";

import {
  CHANNEL_LABEL,
  DELIVERY_TONE,
  notificationError,
  useDeliveries,
  useDeliveryStats,
  useMessageTemplates,
  useResetTemplate,
  useRetryDelivery,
  useSaveTemplate,
  type DeliveryFilters,
  type DeliveryStatus,
  type ExternalChannel,
  type NotificationType,
  type TemplateChannel,
  type TemplatesData,
} from "./api";

export function MessagesView() {
  const [tab, setTab] = useState<"templates" | "log">("templates");
  return (
    <div className="space-y-5">
      <PageHeader title="Messages" description="What members and staff are told, on which channels, and whether it reached them." />
      <div role="tablist" aria-label="Messages" className="flex gap-1 border-b border-border">
        {(
          [
            ["templates", "Message templates"],
            ["log", "Delivery log"],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium", tab === k ? "border-lime text-text" : "border-transparent text-text-muted hover:text-text")}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "templates" ? <TemplatesTab /> : <DeliveryLog />}
    </div>
  );
}

// --- templates ----------------------------------------------------------------------------------

function TemplatesTab() {
  const { data, error, isPending, refetch } = useMessageTemplates();
  const [editing, setEditing] = useState<string | null>(null);
  if (isPending) return <Skeleton className="h-96" />;
  if (error) return <ErrorState error={error} title="Couldn't load message templates" onRetry={() => void refetch()} />;
  const current = data.types.find((t) => t.type === editing);
  return (
    <>
      <Setup data={data} />
      {(["member", "staff"] as const).map((aud) => (
        <Card key={aud}>
          <CardHeader>
            <CardTitle>{aud === "member" ? "To members" : "To staff"}</CardTitle>
            <CardDescription>
              {aud === "member" ? "Sent to members who use the app. Members choose their own channels; WhatsApp is only sent to members who tick it." : "Sent to the staff member concerned."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Table>
              <thead>
                <tr>
                  <Th>Notification</Th>
                  <Th>Channels</Th>
                  <Th className="w-24" />
                </tr>
              </thead>
              <tbody>
                {data.types
                  .filter((t) => t.audience === aud)
                  .map((t) => (
                    <tr key={t.type}>
                      <Td>
                        <p className="font-medium">{t.label}</p>
                        <p className="text-xs text-text-muted">{t.description}</p>
                      </Td>
                      <Td>
                        <ChannelBadges t={t} data={data} />
                      </Td>
                      <Td className="text-right">
                        <Button size="sm" variant="secondary" onClick={() => setEditing(t.type)}>
                          Edit
                        </Button>
                      </Td>
                    </tr>
                  ))}
              </tbody>
            </Table>
          </CardContent>
        </Card>
      ))}
      {current && <TemplateDialog t={current} data={data} onClose={() => setEditing(null)} />}
    </>
  );
}

function Setup({ data }: { data: TemplatesData }) {
  const missing = [
    !data.email_configured && "email isn't configured on this server",
    !data.push_configured && "push notifications aren't configured on this server (VAPID keys)",
    !data.whatsapp_connected && "WhatsApp isn't connected (Enquiries → WhatsApp setup)",
  ].filter(Boolean);
  if (missing.length === 0) return null;
  return <Alert tone="info">Some channels can’t send yet: {missing.join("; ")}. In-app notifications always work.</Alert>;
}

function override(t: NotificationType, channel: TemplateChannel) {
  return t.overrides.find((o) => o.channel === channel);
}

function ChannelBadges({ t, data }: { t: NotificationType; data: TemplatesData }) {
  const state = (c: TemplateChannel): { on: boolean; custom: boolean } => {
    const o = override(t, c);
    if (c === "whatsapp") return { on: Boolean(o?.enabled && o.wa_template_name && data.whatsapp_connected), custom: Boolean(o) };
    return { on: o ? o.enabled : true, custom: Boolean(o && (o.subject || o.body)) };
  };
  return (
    <div className="flex flex-wrap gap-1">
      {(["in_app", "push", "email", "whatsapp"] as const).map((c) => {
        const s = state(c);
        return (
          <Badge key={c} tone={s.on ? (s.custom ? "accent" : "neutral") : "neutral"} className={cn(!s.on && "line-through opacity-60")}>
            {CHANNEL_LABEL[c]}
            {s.on && s.custom ? " · custom" : ""}
          </Badge>
        );
      })}
    </div>
  );
}

function Vars({ t }: { t: NotificationType }) {
  return (
    <p className="text-xs text-text-muted">
      Placeholders:{" "}
      {t.variables.map((v) => (
        <code key={v} className="mr-1 rounded bg-surface-muted px-1">{`{${v}}`}</code>
      ))}
    </p>
  );
}

function TemplateDialog({ t, data, onClose }: { t: NotificationType; data: TemplatesData; onClose: () => void }) {
  const [channel, setChannel] = useState<TemplateChannel>("in_app");
  return (
    <Dialog open onClose={onClose} title={t.label} description={t.description} className="max-w-2xl">
      <div role="tablist" aria-label="Channel" className="inline-flex rounded-md border border-border p-0.5 text-xs font-medium">
        {(["in_app", "push", "email", "whatsapp"] as const).map((c) => (
          <button
            key={c}
            type="button"
            role="tab"
            aria-selected={channel === c}
            onClick={() => setChannel(c)}
            className={cn("rounded px-2.5 py-1", channel === c ? "bg-obsidian text-cloud dark:bg-lime dark:text-obsidian" : "text-text-muted")}
          >
            {CHANNEL_LABEL[c]}
          </button>
        ))}
      </div>
      {channel === "in_app" || channel === "email" ? (
        <TextTemplateForm key={channel} t={t} channel={channel} />
      ) : channel === "push" ? (
        <PushForm key="push" t={t} />
      ) : (
        <WhatsAppForm key="wa" t={t} data={data} />
      )}
    </Dialog>
  );
}

function TextTemplateForm({ t, channel }: { t: NotificationType; channel: "in_app" | "email" }) {
  const o = override(t, channel);
  const save = useSaveTemplate();
  const reset = useResetTemplate();
  const [saved, setSaved] = useState(false);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setSaved(false);
    save.mutate(
      {
        type: t.type,
        channel,
        body: {
          enabled: channel === "in_app" ? true : f.get("enabled") === "on",
          subject: String(f.get("subject") ?? "") || null,
          body: String(f.get("body") ?? "") || null,
          wa_params: [],
        },
      },
      { onSuccess: () => setSaved(true) },
    );
  };
  const err = save.error ?? reset.error;
  return (
    <form onSubmit={submit} className="space-y-4">
      {err && <Alert tone="danger">{notificationError(err)}</Alert>}
      {channel === "email" && (
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" name="enabled" defaultChecked={o ? o.enabled : true} className="size-4 accent-lime" />
          Send this by email (to people who keep it on)
          {!t.email_default && <span className="text-xs text-text-muted">· off by default, people can turn it on</span>}
        </label>
      )}
      <Field label={channel === "email" ? "Subject" : "Title"} hint={`Default: ${t.default_title}`}>
        {(id, d) => <Input id={id} name="subject" maxLength={160} defaultValue={o?.subject ?? ""} placeholder={t.default_title} aria-describedby={d} />}
      </Field>
      <Field label="Message" hint={channel === "email" ? "Plain text. A footer with a link to notification settings is added." : undefined}>
        {(id, d) => <Textarea id={id} name="body" rows={4} maxLength={4000} defaultValue={o?.body ?? ""} placeholder={t.default_body} aria-describedby={d} />}
      </Field>
      <Vars t={t} />
      <p className="text-xs text-text-muted">Leave a field empty to use the default wording.</p>
      <Footer saving={save.isPending} saved={saved} canReset={Boolean(o)} onReset={() => reset.mutate({ type: t.type, channel }, { onSuccess: () => setSaved(true) })} />
    </form>
  );
}

function PushForm({ t }: { t: NotificationType }) {
  const o = override(t, "push");
  const save = useSaveTemplate();
  const [saved, setSaved] = useState(false);
  const on = o ? o.enabled : true;
  return (
    <div className="space-y-3">
      {save.error && <Alert tone="danger">{notificationError(save.error)}</Alert>}
      <p className="text-sm text-text-muted">Push notifications use the in-app title and message. People turn push on per device in their notification settings.</p>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          className="size-4 accent-lime"
          checked={on}
          disabled={save.isPending}
          onChange={(e) => {
            setSaved(false);
            save.mutate({ type: t.type, channel: "push", body: { enabled: e.target.checked, wa_params: [] } }, { onSuccess: () => setSaved(true) });
          }}
        />
        Send this as a push notification
      </label>
      {saved && <p className="text-sm text-success">Saved.</p>}
    </div>
  );
}

function WhatsAppForm({ t, data }: { t: NotificationType; data: TemplatesData }) {
  const o = override(t, "whatsapp");
  const save = useSaveTemplate();
  const reset = useResetTemplate();
  const [saved, setSaved] = useState(false);
  const [key, setKey] = useState(o?.wa_template_name ? `${o.wa_template_name}|${o.wa_language}` : "");
  const tpl = data.whatsapp_templates.find((w) => `${w.name}|${w.language}` === key);
  const [params, setParams] = useState<string[]>(o?.wa_params ?? []);

  if (!data.whatsapp_connected) {
    return <Alert tone="info">Connect the gym’s WhatsApp Business number under Enquiries → WhatsApp setup first.</Alert>;
  }
  if (data.whatsapp_templates.length === 0) {
    return <Alert tone="info">No approved templates yet. Create a template in Meta’s WhatsApp Manager (a Utility template), then sync it under WhatsApp setup.</Alert>;
  }
  const choose = (k: string) => {
    setKey(k);
    const w = data.whatsapp_templates.find((x) => `${x.name}|${x.language}` === k);
    setParams((p) => Array.from({ length: w?.param_count ?? 0 }, (_, i) => p[i] ?? t.variables[i] ?? ""));
  };
  const preview = tpl?.body?.replace(/\{\{\s*(\d+)\s*\}\}/g, (m, n: string) => (params[Number(n) - 1] ? `{${params[Number(n) - 1]}}` : m));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!tpl) return;
    setSaved(false);
    save.mutate(
      { type: t.type, channel: "whatsapp", body: { enabled: true, wa_template_name: tpl.name, wa_language: tpl.language, wa_params: params } },
      { onSuccess: () => setSaved(true) },
    );
  };
  const err = save.error ?? reset.error;
  return (
    <form onSubmit={submit} className="space-y-4">
      {err && <Alert tone="danger">{notificationError(err)}</Alert>}
      <p className="text-sm text-text-muted">
        WhatsApp only allows pre-approved templates for messages the gym starts. Pick one and say which value fills each {"{{n}}"}. It’s only sent to people who turned WhatsApp on for this notification.
      </p>
      <Field label="Approved template">
        {(id) => (
          <Select id={id} value={key} onChange={(e) => choose(e.target.value)} required>
            <option value="">Choose a template</option>
            {data.whatsapp_templates.map((w) => (
              <option key={`${w.name}|${w.language}`} value={`${w.name}|${w.language}`}>
                {w.name} ({w.language})
              </option>
            ))}
          </Select>
        )}
      </Field>
      {params.map((p, i) => (
        <Field key={i} label={`{{${i + 1}}} is filled with`}>
          {(id) => (
            <Select id={id} value={p} required onChange={(e) => setParams((xs) => xs.map((x, j) => (j === i ? e.target.value : x)))}>
              <option value="">Choose a value</option>
              {t.variables.map((v) => (
                <option key={v} value={v}>
                  {humanize(v)}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ))}
      {preview && <p className="whitespace-pre-line rounded-md border border-dashed border-border p-3 text-sm">{preview}</p>}
      <Footer saving={save.isPending} saved={saved} canReset={Boolean(o)} resetLabel="Stop sending on WhatsApp" onReset={() => reset.mutate({ type: t.type, channel: "whatsapp" }, { onSuccess: () => setSaved(true) })} />
    </form>
  );
}

function Footer({ saving, saved, canReset, onReset, resetLabel = "Reset to default" }: { saving: boolean; saved: boolean; canReset: boolean; onReset: () => void; resetLabel?: string }) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {saved && <span className="mr-auto text-sm text-success">Saved.</span>}
      {canReset && (
        <Button type="button" variant="ghost" onClick={onReset} disabled={saving}>
          <RotateCcw aria-hidden /> {resetLabel}
        </Button>
      )}
      <Button type="submit" disabled={saving}>
        {saving ? "Saving…" : "Save"}
      </Button>
    </div>
  );
}

// --- delivery log -------------------------------------------------------------------------------

const STATUSES: DeliveryStatus[] = ["queued", "sending", "sent", "delivered", "read", "failed", "skipped"];

function DeliveryLog() {
  const [f, setF] = useState<DeliveryFilters>({ page: 1 });
  const stats = useDeliveryStats();
  const templates = useMessageTemplates();
  const { data, error, isPending, refetch } = useDeliveries(f);
  const retry = useRetryDelivery();
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-4">
        <StatCard label="Sent (24 h)" value={stats.data?.sent ?? "–"} />
        <StatCard label="Waiting / retrying" value={stats.data?.queued ?? "–"} />
        <StatCard label="Failed (24 h)" value={stats.data?.failed ?? "–"} />
        <StatCard label="Skipped (24 h)" value={stats.data?.skipped ?? "–"} hint="No address, channel off or opted out" />
      </div>
      <div className="flex flex-wrap gap-2">
        <Select aria-label="Status" className="w-auto" value={f.status ?? ""} onChange={(e) => setF((x) => ({ ...x, page: 1, status: (e.target.value || undefined) as DeliveryStatus | undefined }))}>
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {humanize(s)}
            </option>
          ))}
        </Select>
        <Select aria-label="Channel" className="w-auto" value={f.channel ?? ""} onChange={(e) => setF((x) => ({ ...x, page: 1, channel: (e.target.value || undefined) as ExternalChannel | undefined }))}>
          <option value="">All channels</option>
          {(["email", "whatsapp", "push"] as const).map((c) => (
            <option key={c} value={c}>
              {CHANNEL_LABEL[c]}
            </option>
          ))}
        </Select>
        <Select aria-label="Notification" className="w-auto" value={f.type ?? ""} onChange={(e) => setF((x) => ({ ...x, page: 1, type: e.target.value || undefined }))}>
          <option value="">All notifications</option>
          {templates.data?.types.map((t) => (
            <option key={t.type} value={t.type}>
              {t.label}
            </option>
          ))}
        </Select>
      </div>
      {retry.error && <Alert tone="danger">{notificationError(retry.error)}</Alert>}
      {isPending ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load the delivery log" onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <p className="py-10 text-center text-sm text-text-muted">Nothing sent by email, WhatsApp or push yet. In-app notifications aren’t listed here.</p>
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>When</Th>
                <Th>To</Th>
                <Th>Notification</Th>
                <Th>Channel</Th>
                <Th>Status</Th>
                <Th className="w-24" />
              </tr>
            </thead>
            <tbody>
              {data.items.map((d) => (
                <tr key={d.id}>
                  <Td className="whitespace-nowrap text-sm">{formatDateTime(d.created_at)}</Td>
                  <Td>
                    {d.recipient_name ?? "–"}
                    {d.recipient && <span className="block text-xs text-text-muted">{d.recipient}</span>}
                  </Td>
                  <Td>
                    <span className="line-clamp-1">{d.title}</span>
                    <span className="block text-xs text-text-muted">{d.type_label}</span>
                  </Td>
                  <Td>{CHANNEL_LABEL[d.channel]}</Td>
                  <Td>
                    <Badge tone={DELIVERY_TONE[d.status]}>{humanize(d.status)}</Badge>
                    {d.attempts > 1 && <span className="ml-1 text-xs text-text-muted">{d.attempts} tries</span>}
                    {d.last_error && <span className="block max-w-xs text-xs text-text-muted">{d.last_error}</span>}
                    {d.next_attempt_at && d.attempts > 0 && <span className="block text-xs text-text-muted">Next try {formatDateTime(d.next_attempt_at)}</span>}
                  </Td>
                  <Td className="text-right">
                    {(d.status === "failed" || d.status === "skipped") && (
                      <Button size="sm" variant="secondary" disabled={retry.isPending} onClick={() => retry.mutate(d.id)}>
                        Retry
                      </Button>
                    )}
                  </Td>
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
