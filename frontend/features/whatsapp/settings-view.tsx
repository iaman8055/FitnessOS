"use client";

import { CheckCircle2, Copy, RefreshCw } from "lucide-react";
import { useState, type FormEvent } from "react";

import { DefinitionList, PageHeader, Table, Td, Th } from "@/components/data/data";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Textarea } from "@/components/ui/controls";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { leadError } from "@/features/leads/api";
import { LeadsTabs } from "@/features/leads/lead-dialogs";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDateTime, humanize } from "@/lib/format";

import { useConnectWa, useDisconnectWa, useSimulateInbound, useSyncTemplates, useTemplates, useWaAccount, type WaAccount } from "./api";

export function WhatsAppSettingsView() {
  const { me } = useAuth();
  const admin = me?.permissions.includes("whatsapp.manage") ?? false;
  const { data, error, isPending, refetch } = useWaAccount();

  return (
    <div className="space-y-5">
      <PageHeader title="Enquiries" description="Connect the gym's WhatsApp Business number (Meta Cloud API) to reply to enquiries and send approved templates." />
      <LeadsTabs />
      {isPending ? (
        <Skeleton className="h-64" />
      ) : error ? (
        error instanceof ApiError && error.isFeatureLocked ? (
          <Alert tone="danger">{leadError(error)} The enquiry pipeline still works without it.</Alert>
        ) : (
          <ErrorState error={error} title="Couldn't load WhatsApp settings" onRetry={() => void refetch()} />
        )
      ) : (
        <>
          <AccountCard account={data} admin={admin} />
          {data.connected && <TemplatesCard admin={admin} syncedAt={data.templates_synced_at} />}
          {data.connected && data.can_simulate && admin && <SimulatorCard />}
        </>
      )}
    </div>
  );
}

function AccountCard({ account: a, admin }: { account: WaAccount; admin: boolean }) {
  const [editing, setEditing] = useState(!a.connected);
  const disconnect = useDisconnectWa();
  const [copied, setCopied] = useState(false);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          WhatsApp Business number
          {a.connected && <Badge tone={a.status === "active" ? "success" : "danger"}>{a.status === "active" ? "Connected" : "Needs attention"}</Badge>}
          {a.provider === "fake" && <Badge tone="warning">Development mode</Badge>}
        </CardTitle>
        <CardDescription>Only the official Cloud API is used. Messages are sent from this number; the access token is stored encrypted.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {a.provider === "disabled" && <Alert tone="info">WhatsApp is turned off on this server (WHATSAPP_PROVIDER=disabled).</Alert>}
        {a.last_error && <Alert tone="danger">{a.last_error}</Alert>}
        {a.connected && (
          <DefinitionList
            items={[
              ["Number", a.display_phone ?? "–"],
              ["Business name", a.verified_name ?? "–"],
              ["Phone number ID", a.phone_number_id ?? "–"],
              ["Business account ID", a.waba_id ?? "–"],
              ["Token", a.token_hint ? `…${a.token_hint}` : "–"],
            ]}
          />
        )}
        <div className="space-y-1.5 rounded-md bg-surface-muted p-3 text-sm">
          <p className="font-medium">Webhook for Meta’s app settings</p>
          <p className="flex flex-wrap items-center gap-2">
            <code className="break-all text-xs">{a.webhook_url}</code>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                void navigator.clipboard.writeText(a.webhook_url).then(() => setCopied(true));
              }}
            >
              {copied ? <CheckCircle2 aria-hidden /> : <Copy aria-hidden />} {copied ? "Copied" : "Copy"}
            </Button>
          </p>
          <p className="text-xs text-text-muted">
            Subscribe to the <code>messages</code> field. The verify token and app secret are server settings
            {a.webhook_ready ? " and are configured." : ", and are NOT configured yet: ask your FitnessOS administrator."}
          </p>
        </div>
        {admin &&
          (editing ? (
            <ConnectForm onDone={() => setEditing(false)} canCancel={a.connected} />
          ) : (
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" onClick={() => setEditing(true)}>
                Update token or number
              </Button>
              <Button
                variant="ghost"
                className="text-danger"
                disabled={disconnect.isPending}
                onClick={() => {
                  if (window.confirm("Disconnect WhatsApp? Incoming messages stop arriving until you reconnect.")) disconnect.mutate();
                }}
              >
                Disconnect
              </Button>
            </div>
          ))}
        {!admin && !a.connected && <p className="text-sm text-text-muted">Ask the gym owner to connect the number.</p>}
      </CardContent>
    </Card>
  );
}

function ConnectForm({ onDone, canCancel }: { onDone: () => void; canCancel: boolean }) {
  const connect = useConnectWa();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    connect.mutate(
      { waba_id: String(f.get("waba_id")).trim(), phone_number_id: String(f.get("phone_number_id")).trim(), access_token: String(f.get("access_token")).trim() },
      { onSuccess: onDone },
    );
  };
  return (
    <form onSubmit={submit} className="space-y-4" autoComplete="off">
      {connect.error && <Alert tone="danger">{leadError(connect.error)}</Alert>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="WhatsApp Business account ID">{(id) => <Input id={id} name="waba_id" required inputMode="numeric" pattern="[0-9]{5,32}" />}</Field>
        <Field label="Phone number ID">{(id) => <Input id={id} name="phone_number_id" required inputMode="numeric" pattern="[0-9]{5,32}" />}</Field>
      </div>
      <Field label="Permanent access token" hint="A system-user token with whatsapp_business_messaging and whatsapp_business_management. It's checked with Meta, then stored encrypted.">
        {(id, describedBy) => <Textarea id={id} name="access_token" required minLength={20} maxLength={1024} rows={2} aria-describedby={describedBy} spellCheck={false} />}
      </Field>
      <div className="flex justify-end gap-2">
        {canCancel && (
          <Button type="button" variant="secondary" onClick={onDone}>
            Cancel
          </Button>
        )}
        <Button type="submit" disabled={connect.isPending}>
          {connect.isPending ? "Checking with Meta…" : "Connect"}
        </Button>
      </div>
    </form>
  );
}

function TemplatesCard({ admin, syncedAt }: { admin: boolean; syncedAt: string | null }) {
  const templates = useTemplates(false);
  const sync = useSyncTemplates();
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div>
          <CardTitle>Message templates</CardTitle>
          <CardDescription>
            Create and get templates approved in Meta’s WhatsApp Manager, then sync them here. {syncedAt ? `Last synced ${formatDateTime(syncedAt)}.` : "Not synced yet."}
          </CardDescription>
        </div>
        {admin && (
          <Button size="sm" variant="secondary" disabled={sync.isPending} onClick={() => sync.mutate()}>
            <RefreshCw aria-hidden className={sync.isPending ? "animate-spin" : ""} /> Sync
          </Button>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        {sync.error && <Alert tone="danger">{leadError(sync.error)}</Alert>}
        {!templates.data ? (
          <Skeleton className="h-24" />
        ) : templates.data.length === 0 ? (
          <p className="text-sm text-text-muted">No templates synced.</p>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Template</Th>
                <Th>Category</Th>
                <Th>Status</Th>
                <Th>Text</Th>
              </tr>
            </thead>
            <tbody>
              {templates.data.map((t) => (
                <tr key={t.id}>
                  <Td>
                    {t.name}
                    <span className="block text-xs text-text-muted">{t.language}</span>
                  </Td>
                  <Td>{humanize(t.category)}</Td>
                  <Td>
                    <Badge tone={t.status === "approved" ? "success" : t.status === "rejected" ? "danger" : "warning"}>{humanize(t.status)}</Badge>
                  </Td>
                  <Td className="max-w-md text-sm text-text-muted">
                    <span className="line-clamp-2">{t.body ?? "–"}</span>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function SimulatorCard() {
  const simulate = useSimulateInbound();
  const [sent, setSent] = useState(false);
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setSent(false);
    simulate.mutate(
      { phone: String(f.get("phone")), name: String(f.get("name") || "") || null, text: String(f.get("text")) },
      { onSuccess: () => setSent(true) },
    );
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>Simulate an incoming message</CardTitle>
        <CardDescription>Development only. Runs the same path as a real webhook: a new number becomes an enquiry; STOP and START change consent.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-[1fr_1fr_2fr_auto] sm:items-end">
          <Field label="From number">{(id) => <Input id={id} name="phone" required defaultValue="+919800000123" />}</Field>
          <Field label="WhatsApp name">{(id) => <Input id={id} name="name" defaultValue="Asha Rao" />}</Field>
          <Field label="Message">{(id) => <Input id={id} name="text" required defaultValue="Hi, what are your monthly fees?" />}</Field>
          <Button type="submit" disabled={simulate.isPending}>
            Receive
          </Button>
        </form>
        {simulate.error && <Alert tone="danger" className="mt-3">{leadError(simulate.error)}</Alert>}
        {sent && <p className="mt-3 text-sm text-success">Received. Check the inbox and the pipeline.</p>}
      </CardContent>
    </Card>
  );
}
