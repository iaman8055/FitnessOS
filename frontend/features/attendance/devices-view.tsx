"use client";

import { Copy, Cpu, KeyRound, ListChecks, Plus, ScrollText, Server, Trash2 } from "lucide-react";
import { useState } from "react";

import { PageHeader, Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { useBranches } from "@/features/gym-settings/api";
import { formatDateTime, formatRelative } from "@/lib/format";

import {
  attendanceError,
  HEALTH,
  useAgents,
  useCreateAgent,
  useDevices,
  useEnroll,
  useEnrollments,
  useRotateAgent,
  useSaveDevice,
  useSyncLogs,
  useUnenroll,
  useUpdateAgent,
  type Agent,
  type Device,
} from "./api";
import { AttendanceTabs } from "./attendance-view";
import { MemberSearch, type PickedMember } from "./member-search";

export function DevicesView() {
  const devices = useDevices();
  const agents = useAgents();
  const [dialog, setDialog] = useState<null | "device" | "agent">(null);
  const [editing, setEditing] = useState<Device | null>(null);
  const [logs, setLogs] = useState<{ deviceId?: string; agentId?: string; title: string } | null>(null);
  const [enrolFor, setEnrolFor] = useState<Device | null>(null);
  const [token, setToken] = useState<{ agent: Agent; token: string } | null>(null);
  const rotate = useRotateAgent();
  const updateAgent = useUpdateAgent();

  const locked = devices.error ?? agents.error;
  return (
    <div className="space-y-5">
      <PageHeader
        title="Attendance"
        description="Biometric devices and local agents. Fingerprint and face data stay on the devices; FitnessOS only receives user numbers and punch times."
        actions={
          !locked && (
            <>
              <Button variant="secondary" onClick={() => setDialog("agent")}>
                <Server aria-hidden /> Add agent
              </Button>
              <Button onClick={() => { setEditing(null); setDialog("device"); }}>
                <Plus aria-hidden /> Add device
              </Button>
            </>
          )
        }
      />
      <AttendanceTabs />
      <Alert tone="info">
        Device support is still being validated with real hardware. Check the compatibility notes before buying devices; front-desk check-in always works.
      </Alert>
      {rotate.error && <Alert tone="danger">{attendanceError(rotate.error)}</Alert>}

      {devices.isPending ? (
        <Skeleton className="h-48" />
      ) : locked ? (
        <ErrorState error={locked} title={attendanceError(locked)} />
      ) : (
        <>
          <section className="space-y-3">
            <h2 className="text-lg font-semibold">Devices</h2>
            {devices.data!.length === 0 ? (
              <EmptyState icon={Cpu} title="No devices yet" description="Add a device that pushes to FitnessOS (ADMS) or one read by a local agent." />
            ) : (
              <div className="overflow-x-auto rounded-md border border-border">
                <Table>
                  <thead>
                    <tr>
                      <Th>Device</Th>
                      <Th>Connection</Th>
                      <Th>Status</Th>
                      <Th className="text-right">Enrolled</Th>
                      <Th />
                    </tr>
                  </thead>
                  <tbody>
                    {devices.data!.map((d) => (
                      <tr key={d.id}>
                        <Td>
                          <span className="font-medium">{d.name}</span>
                          <span className="block text-xs text-text-muted">
                            {d.branch_name}
                            {(d.manufacturer || d.model) && ` · ${[d.manufacturer, d.model].filter(Boolean).join(" ")}`}
                            {d.direction_mode === "in_out" ? " · in/out" : " · entry only"}
                          </span>
                        </Td>
                        <Td className="text-sm">
                          {d.connection_method === "adms_push" ? `ADMS push · SN ${d.serial_no}` : `Agent · ${d.agent_name}`}
                          <span className="block font-mono text-[11px] text-text-muted">{d.id}</span>
                        </Td>
                        <Td>
                          <Badge tone={HEALTH[d.health].tone}>{HEALTH[d.health].label}</Badge>
                          {d.last_seen_at && <span className="block text-xs text-text-muted">seen {formatRelative(d.last_seen_at)}</span>}
                          {d.last_error && <span className="block text-xs text-danger">{d.last_error}</span>}
                          {d.unmapped_refs > 0 && <span className="block text-xs text-warning">{d.unmapped_refs} unknown user number(s)</span>}
                        </Td>
                        <Td className="tabular text-right">{d.enrollments}</Td>
                        <Td className="whitespace-nowrap text-right">
                          <Button size="icon" variant="ghost" aria-label={`Enrolments on ${d.name}`} onClick={() => setEnrolFor(d)}>
                            <ListChecks />
                          </Button>
                          <Button size="icon" variant="ghost" aria-label={`Sync log for ${d.name}`} onClick={() => setLogs({ deviceId: d.id, title: d.name })}>
                            <ScrollText />
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => { setEditing(d); setDialog("device"); }}>
                            Edit
                          </Button>
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            )}
          </section>

          <section className="space-y-3">
            <h2 className="text-lg font-semibold">Local agents</h2>
            <p className="text-sm text-text-muted">An agent runs on a computer at the gym and reads devices that can&apos;t push to the internet themselves.</p>
            {agents.data?.length === 0 ? (
              <p className="text-sm text-text-muted">No agents.</p>
            ) : (
              <div className="grid gap-4 md:grid-cols-2">
                {agents.data?.map((a) => (
                  <Card key={a.id}>
                    <CardHeader>
                      <div className="flex items-start justify-between gap-2">
                        <CardTitle className="text-base">{a.name}</CardTitle>
                        <Badge tone={HEALTH[a.health].tone}>{HEALTH[a.health].label}</Badge>
                      </div>
                      <CardDescription>
                        {a.branch_name} · {a.devices} device(s){a.version && ` · v${a.version}`}
                        {a.hostname && ` · ${a.hostname}`}
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-2 text-sm">
                      <p className="text-text-muted">
                        {a.last_heartbeat_at ? `Last heartbeat ${formatRelative(a.last_heartbeat_at)}` : "Never connected"}
                        {a.credential_hint && ` · token …${a.credential_hint}`}
                      </p>
                      {a.last_error && <p className="text-danger">{a.last_error}</p>}
                      <div className="flex flex-wrap gap-2">
                        <Button size="sm" variant="secondary" disabled={rotate.isPending} onClick={() => rotate.mutate(a.id, { onSuccess: (r) => setToken(r) })}>
                          <KeyRound aria-hidden /> New token
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setLogs({ agentId: a.id, title: a.name })}>
                          Sync log
                        </Button>
                        <Button size="sm" variant="ghost" disabled={updateAgent.isPending} onClick={() => updateAgent.mutate({ id: a.id, body: { status: a.status === "active" ? "disabled" : "active" } })}>
                          {a.status === "active" ? "Disable" : "Enable"}
                        </Button>
                      </div>
                      {a.status === "disabled" && <p className="text-xs text-text-muted">Disabling revokes the token. Issue a new one after enabling.</p>}
                    </CardContent>
                  </Card>
                ))}
              </div>
            )}
          </section>
        </>
      )}

      <DeviceDialog key={editing?.id ?? "new"} open={dialog === "device"} onClose={() => setDialog(null)} device={editing} agents={agents.data ?? []} />
      <AgentDialog open={dialog === "agent"} onClose={() => setDialog(null)} onCreated={(r) => { setDialog(null); setToken(r); }} />
      <TokenDialog value={token} onClose={() => setToken(null)} />
      <LogsDialog target={logs} onClose={() => setLogs(null)} />
      <EnrolmentsDialog key={enrolFor?.id ?? "none"} device={enrolFor} onClose={() => setEnrolFor(null)} />
    </div>
  );
}

function DeviceDialog({ open, onClose, device, agents }: { open: boolean; onClose: () => void; device: Device | null; agents: Agent[] }) {
  const save = useSaveDevice();
  const branches = useBranches();
  const [method, setMethod] = useState<"adms_push" | "agent">(device?.connection_method ?? "adms_push");
  const close = () => {
    save.reset();
    onClose();
  };
  const origin = typeof window !== "undefined" ? window.location.host : "your-domain";
  return (
    <Dialog open={open} onClose={close} title={device ? `Edit ${device.name}` : "Add device"} className="max-w-xl">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          const str = (k: string) => String(f.get(k) ?? "").trim() || null;
          const allow = String(f.get("ip_allowlist") ?? "").split(",").map((x) => x.trim()).filter(Boolean);
          const common = {
            name: String(f.get("name")).trim(),
            branch_id: String(f.get("branch_id")),
            manufacturer: str("manufacturer"),
            model: str("model"),
            firmware: str("firmware"),
            direction_mode: f.get("direction_mode") as Device["direction_mode"],
            timezone: str("timezone"),
            ip_allowlist: allow,
          };
          save.mutate(
            device
              ? { id: device.id, body: { ...common, status: f.get("status") as Device["status"] } }
              : { body: { ...common, connection_method: method, serial_no: method === "adms_push" ? str("serial_no") : null, agent_id: method === "agent" ? str("agent_id") : null } },
            { onSuccess: close },
          );
        }}
      >
        {save.error && <Alert tone="danger">{attendanceError(save.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField label="Name" name="name" required minLength={2} defaultValue={device?.name} placeholder="Main entrance" />
          <Field label="Branch">
            {(id) => (
              <Select id={id} name="branch_id" defaultValue={device?.branch_id ?? branches.data?.[0]?.id} required>
                {branches.data?.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        {!device && (
          <fieldset className="space-y-2 text-sm">
            <legend className="font-medium">Connection</legend>
            <label className="flex items-start gap-2">
              <input type="radio" checked={method === "adms_push"} onChange={() => setMethod("adms_push")} className="mt-0.5 size-4 accent-lime-strong" />
              <span>
                Device pushes to FitnessOS (ZKTeco/eSSL ADMS)
                <span className="block text-xs text-text-muted">
                  On the device: Comm → Cloud server → server address <span className="font-mono">{origin}</span>, port 80/443.
                </span>
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input type="radio" checked={method === "agent"} onChange={() => setMethod("agent")} disabled={agents.length === 0} className="mt-0.5 size-4 accent-lime-strong" />
              <span>
                Read by a local agent {agents.length === 0 && <span className="text-xs text-text-muted">(add an agent first)</span>}
              </span>
            </label>
          </fieldset>
        )}
        {!device && method === "adms_push" && <FormField label="Serial number" name="serial_no" required minLength={4} maxLength={40} pattern="[A-Za-z0-9_-]+" />}
        {!device && method === "agent" && (
          <Field label="Agent">
            {(id) => (
              <Select id={id} name="agent_id" required>
                {agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} ({a.branch_name})
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <div className="grid gap-4 sm:grid-cols-3">
          <FormField label="Manufacturer" name="manufacturer" defaultValue={device?.manufacturer ?? ""} placeholder="eSSL" />
          <FormField label="Model" name="model" defaultValue={device?.model ?? ""} />
          <FormField label="Firmware" name="firmware" defaultValue={device?.firmware ?? ""} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Direction" hint="Only choose in/out if members punch on the way out too">
            {(id) => (
              <Select id={id} name="direction_mode" defaultValue={device?.direction_mode ?? "entry_only"}>
                <option value="entry_only">Entry only</option>
                <option value="in_out">In and out</option>
              </Select>
            )}
          </Field>
          <FormField label="Device time zone" name="timezone" defaultValue={device?.timezone ?? ""} placeholder="Same as gym" />
        </div>
        <FormField
          label="Allowed IP addresses (ADMS)"
          name="ip_allowlist"
          defaultValue={device?.ip_allowlist.join(", ") ?? ""}
          placeholder="Your gym's public IP, comma-separated"
        />
        {device && (
          <Field label="Status">
            {(id) => (
              <Select id={id} name="status" defaultValue={device.status}>
                <option value="active">Active</option>
                <option value="disabled">Disabled (punches are refused)</option>
              </Select>
            )}
          </Field>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending}>
            Save device
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function AgentDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (r: { agent: Agent; token: string }) => void }) {
  const create = useCreateAgent();
  const branches = useBranches();
  return (
    <Dialog open={open} onClose={() => { create.reset(); onClose(); }} title="Add local agent" description="You'll get a token to put in the agent's config file.">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          create.mutate({ name: String(f.get("name")).trim(), branch_id: String(f.get("branch_id")) }, { onSuccess: (r) => { create.reset(); onCreated(r); } });
        }}
      >
        {create.error && <Alert tone="danger">{attendanceError(create.error)}</Alert>}
        <FormField label="Name" name="name" required minLength={2} placeholder="Reception PC" />
        <Field label="Branch">
          {(id) => (
            <Select id={id} name="branch_id" required>
              {branches.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={create.isPending}>
            Create agent
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function TokenDialog({ value, onClose }: { value: { agent: Agent; token: string } | null; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <Dialog open={value !== null} onClose={() => { setCopied(false); onClose(); }} title={`Token for ${value?.agent.name ?? ""}`} description="Shown once. Put it in agent.toml as `token`. Any previous token has stopped working.">
      <div className="space-y-4">
        <p className="break-all rounded-md bg-surface-muted p-3 font-mono text-sm">{value?.token}</p>
        <div className="flex justify-end gap-2">
          <Button
            variant="secondary"
            onClick={() => {
              if (value) void navigator.clipboard.writeText(value.token).then(() => setCopied(true));
            }}
          >
            <Copy aria-hidden /> {copied ? "Copied" : "Copy"}
          </Button>
          <Button onClick={() => { setCopied(false); onClose(); }}>I&apos;ve saved it</Button>
        </div>
      </div>
    </Dialog>
  );
}

function LogsDialog({ target, onClose }: { target: { deviceId?: string; agentId?: string; title: string } | null; onClose: () => void }) {
  const { data, isPending, error } = useSyncLogs(target ? { deviceId: target.deviceId, agentId: target.agentId } : null);
  return (
    <Dialog open={target !== null} onClose={onClose} title={`Sync log · ${target?.title ?? ""}`} className="max-w-2xl">
      {isPending ? (
        <Skeleton className="h-40" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load the log" />
      ) : data.length === 0 ? (
        <p className="text-sm text-text-muted">No uploads yet.</p>
      ) : (
        <ul className="max-h-96 divide-y divide-border overflow-y-auto text-sm">
          {data.map((l) => (
            <li key={l.id} className="flex items-center justify-between gap-3 py-2">
              <span>
                {formatDateTime(l.started_at)}
                {l.error && <span className="block text-xs text-warning">{l.error}</span>}
              </span>
              <span className="tabular text-text-muted">
                {l.events_new} new / {l.events_received} received <Badge tone={l.status === "ok" ? "success" : l.status === "partial" ? "warning" : "danger"}>{l.status}</Badge>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}

function EnrolmentsDialog({ device, onClose }: { device: Device | null; onClose: () => void }) {
  const list = useEnrollments({ deviceId: device?.id }, Boolean(device));
  const enrol = useEnroll();
  const unenrol = useUnenroll();
  const [member, setMember] = useState<PickedMember | null>(null);
  const [ref, setRef] = useState("");
  const [consent, setConsent] = useState(false);
  return (
    <Dialog open={device !== null} onClose={onClose} title={`Enrolments · ${device?.name ?? ""}`} description="Link the user number a member was enrolled under on this device." className="max-w-2xl">
      <div className="space-y-4">
        {(enrol.error || unenrol.error) && <Alert tone="danger">{attendanceError(enrol.error ?? unenrol.error)}</Alert>}
        <div className="space-y-3 rounded-md border border-border p-3">
          <MemberSearch value={member} onChange={setMember} />
          <FormField label="User number on the device" value={ref} onChange={(e) => setRef(e.target.value)} maxLength={40} />
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5 size-4 accent-lime-strong" />
            The member agreed to biometric enrolment on the device
          </label>
          <Button
            size="sm"
            disabled={!member || !ref.trim() || !consent || enrol.isPending}
            onClick={() =>
              device && member && enrol.mutate({ member_id: member.id, device_id: device.id, device_user_ref: ref.trim(), consent_confirmed: consent }, { onSuccess: () => { setMember(null); setRef(""); setConsent(false); } })
            }
          >
            <Plus aria-hidden /> Link
          </Button>
        </div>
        {list.isPending ? (
          <Skeleton className="h-32" />
        ) : (
          <ul className="max-h-72 divide-y divide-border overflow-y-auto text-sm">
            {list.data?.map((e) => (
              <li key={e.id} className="flex items-center justify-between gap-3 py-2">
                <span>
                  <span className="tabular font-semibold">{e.device_user_ref}</span> · {e.member_name} <span className="text-text-muted">{e.member_code}</span>
                  {!e.device_id && <span className="text-xs text-text-muted"> (all devices)</span>}
                </span>
                <Button size="icon" variant="ghost" aria-label={`Remove link for ${e.device_user_ref}`} disabled={unenrol.isPending} onClick={() => unenrol.mutate(e.id)}>
                  <Trash2 />
                </Button>
              </li>
            ))}
            {list.data?.length === 0 && <li className="py-2 text-text-muted">No members linked yet.</li>}
          </ul>
        )}
      </div>
    </Dialog>
  );
}
