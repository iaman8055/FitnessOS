"use client";

import { Copy, Lock, MailPlus, Pencil, Plus, Search, ShieldCheck, Trash2, Users } from "lucide-react";
import { useDeferredValue, useState, type FormEvent } from "react";

import { PageHeader, Pagination, Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, Select } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useBranches } from "@/features/gym-settings/api";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDate, formatRelative, humanize, statusTone } from "@/lib/format";
import { cn } from "@/lib/utils";

import {
  useDeleteRole,
  useInvitations,
  useInvite,
  usePermissionCatalog,
  useRevokeInvitation,
  useRoles,
  useSaveRole,
  useSetStaffActive,
  useStaff,
  useUpdateStaff,
  type Permission,
  type Role,
  type Staff,
} from "./api";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail : "Something went wrong. Try again.");
type Tab = "staff" | "invitations" | "roles";

export function StaffView() {
  const { me } = useAuth();
  const can = (k: string) => me?.permissions.includes(k) ?? false;
  const [tab, setTab] = useState<Tab>("staff");
  const [inviting, setInviting] = useState(false);
  const tabs: { key: Tab; label: string; show: boolean }[] = [
    { key: "staff", label: "Team", show: can("staff.read") },
    { key: "invitations", label: "Invitations", show: can("staff.invite") },
    { key: "roles", label: "Roles", show: can("roles.read") },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Staff & roles"
        description="Who works at the gym, what they can do and which branches they cover."
        actions={
          can("staff.invite") && (
            <Button onClick={() => setInviting(true)}>
              <MailPlus aria-hidden /> Invite
            </Button>
          )
        }
      />
      <div role="tablist" aria-label="Staff sections" className="flex gap-1 border-b border-border">
        {tabs
          .filter((t) => t.show)
          .map((t) => (
            <button
              key={t.key}
              role="tab"
              type="button"
              aria-selected={tab === t.key}
              onClick={() => setTab(t.key)}
              className={cn(
                "-mb-px border-b-2 px-4 py-2 text-sm font-medium",
                tab === t.key ? "border-lime-strong text-text" : "border-transparent text-text-muted hover:text-text",
              )}
            >
              {t.label}
            </button>
          ))}
      </div>
      {tab === "staff" && <TeamTab canManage={can("staff.manage")} />}
      {tab === "invitations" && <InvitationsTab />}
      {tab === "roles" && <RolesTab canManage={can("roles.manage")} />}
      <InviteDialog open={inviting} onClose={() => setInviting(false)} />
    </div>
  );
}

// --- team ----------------------------------------------------------------------------------

function TeamTab({ canManage }: { canManage: boolean }) {
  const { me } = useAuth();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const q = useDeferredValue(search.trim().length >= 2 ? search.trim() : "");
  const { data, error, isPending, refetch } = useStaff({ q, page });
  const branches = useBranches();
  const setActive = useSetStaffActive();
  const [editing, setEditing] = useState<Staff | null>(null);
  const branchName = (id: string) => branches.data?.find((b) => b.id === id)?.name ?? "Unknown branch";

  return (
    <div className="space-y-4">
      <div className="relative max-w-md">
        <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-muted" />
        <Input
          type="search"
          aria-label="Search staff"
          placeholder="Search by name or email"
          className="pl-9"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
        />
      </div>
      {setActive.error && <Alert tone="danger">{errorText(setActive.error)}</Alert>}
      {isPending ? (
        <Skeleton className="h-64" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load staff" onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <EmptyState icon={Users} title={q ? "No one matches" : "No staff yet"} description="Invite staff and trainers by email." />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Name</Th>
                <Th>Type</Th>
                <Th>Roles</Th>
                <Th>Branches</Th>
                <Th>Last sign-in</Th>
                <Th>Status</Th>
                {canManage && <Th className="sr-only">Actions</Th>}
              </tr>
            </thead>
            <tbody>
              {data.items.map((s) => {
                const self = s.id === me?.gym?.gym_user_id;
                return (
                  <tr key={s.id}>
                    <Td>
                      <p className="font-medium">
                        {s.full_name} {self && <span className="text-xs text-text-muted">(you)</span>}
                      </p>
                      <p className="text-xs text-text-muted">{s.email ?? s.phone}</p>
                    </Td>
                    <Td>{humanize(s.kind)}</Td>
                    <Td>{s.roles.map((r) => r.name).join(", ") || "—"}</Td>
                    <Td className="text-text-muted">{s.branch_scope ? s.branch_scope.map(branchName).join(", ") : "All"}</Td>
                    <Td className="whitespace-nowrap text-text-muted">{s.last_login_at ? formatRelative(s.last_login_at) : "Never"}</Td>
                    <Td>
                      <Badge tone={statusTone(s.status)}>{humanize(s.status)}</Badge>
                    </Td>
                    {canManage && (
                      <Td className="whitespace-nowrap text-right">
                        <Button size="icon" variant="ghost" aria-label={`Edit ${s.full_name}`} onClick={() => setEditing(s)}>
                          <Pencil />
                        </Button>
                        {!self && (
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={setActive.isPending}
                            onClick={() => setActive.mutate({ id: s.id, active: s.status !== "active" })}
                          >
                            {s.status === "active" ? "Disable" : "Enable"}
                          </Button>
                        )}
                      </Td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </Table>
          <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
        </>
      )}
      <EditStaffDialog staff={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

function EditStaffDialog({ staff, onClose }: { staff: Staff | null; onClose: () => void }) {
  const roles = useRoles(staff !== null);
  const branches = useBranches();
  const update = useUpdateStaff();
  const assignable = roles.data?.filter((r) => r.template_key !== "owner" && r.template_key !== "member") ?? [];
  const isOwner = staff?.kind === "owner";

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!staff) return;
    const f = new FormData(e.currentTarget);
    const roleIds = f.getAll("role").map(String);
    const allBranches = f.get("all_branches") === "on";
    update.mutate(
      {
        id: staff.id,
        body: {
          ...(isOwner ? {} : { role_ids: roleIds }),
          branch_scope: allBranches ? null : f.getAll("branch").map(String),
        },
      },
      {
        onSuccess: () => {
          update.reset();
          onClose();
        },
      },
    );
  };

  return (
    <Dialog
      open={staff !== null}
      onClose={() => {
        update.reset();
        onClose();
      }}
      title={`Edit ${staff?.full_name ?? ""}`}
      description="Changes apply to their next request. They don't need to sign in again."
    >
      {staff && (
        <form key={staff.id} onSubmit={submit} className="space-y-5">
          {update.error && <Alert tone="danger">{errorText(update.error)}</Alert>}
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Roles</legend>
            {isOwner ? (
              <p className="text-sm text-text-muted">Owners always have full access.</p>
            ) : roles.isPending ? (
              <Skeleton className="h-20" />
            ) : (
              assignable.map((r) => (
                <label key={r.id} className="flex items-start gap-2 text-sm">
                  <input
                    type="checkbox"
                    name="role"
                    value={r.id}
                    defaultChecked={staff.roles.some((x) => x.id === r.id)}
                    className="mt-0.5 size-4 accent-lime-strong"
                  />
                  <span>
                    {r.name} {!r.is_system && <Badge tone="neutral">Custom</Badge>}
                    {r.description && <span className="block text-xs text-text-muted">{r.description}</span>}
                  </span>
                </label>
              ))
            )}
          </fieldset>
          <BranchScopeField scope={staff.branch_scope} branches={branches.data ?? []} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={update.isPending}>
              {update.isPending ? "Saving…" : "Save"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function BranchScopeField({ scope, branches }: { scope: string[] | null; branches: { id: string; name: string }[] }) {
  const [all, setAll] = useState(scope === null);
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium">Branch access</legend>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" name="all_branches" checked={all} onChange={(e) => setAll(e.target.checked)} className="size-4 accent-lime-strong" />
        All branches (including future ones)
      </label>
      {!all && (
        <div className="grid gap-2 pl-6 sm:grid-cols-2">
          {branches.map((b) => (
            <label key={b.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" name="branch" value={b.id} defaultChecked={scope?.includes(b.id)} className="size-4 accent-lime-strong" />
              {b.name}
            </label>
          ))}
        </div>
      )}
    </fieldset>
  );
}

// --- invitations ---------------------------------------------------------------------------

function InvitationsTab() {
  const [status, setStatus] = useState<"pending" | "accepted" | "revoked" | "">("pending");
  const [page, setPage] = useState(1);
  const { data, error, isPending, refetch } = useInvitations({ status: status || undefined, page });
  const revoke = useRevokeInvitation();
  return (
    <div className="space-y-4">
      <Select aria-label="Filter invitations" className="sm:w-48" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
        <option value="pending">Pending</option>
        <option value="accepted">Accepted</option>
        <option value="revoked">Revoked</option>
        <option value="">All</option>
      </Select>
      {revoke.error && <Alert tone="danger">{errorText(revoke.error)}</Alert>}
      {isPending ? (
        <Skeleton className="h-48" />
      ) : error ? (
        <ErrorState error={error} title="Couldn't load invitations" onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <EmptyState icon={MailPlus} title="No invitations" description="Invitations you send appear here until they're accepted." />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Person</Th>
                <Th>As</Th>
                <Th>Sent</Th>
                <Th>Expires</Th>
                <Th>Status</Th>
                <Th className="sr-only">Actions</Th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((i) => (
                <tr key={i.id}>
                  <Td>
                    <p className="font-medium">{i.full_name}</p>
                    <p className="text-xs text-text-muted">{i.email}</p>
                  </Td>
                  <Td>{humanize(i.kind)}</Td>
                  <Td className="text-text-muted">{formatDate(i.created_at)}</Td>
                  <Td className="text-text-muted">{formatDate(i.expires_at)}</Td>
                  <Td>
                    <Badge tone={i.status === "expired" ? "warning" : statusTone(i.status)}>{humanize(i.status)}</Badge>
                  </Td>
                  <Td className="text-right">
                    {i.status === "pending" && (
                      <Button size="sm" variant="ghost" disabled={revoke.isPending} onClick={() => revoke.mutate(i.id)}>
                        Revoke
                      </Button>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
        </>
      )}
    </div>
  );
}

function InviteDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { me } = useAuth();
  const invite = useInvite();
  const roles = useRoles(open);
  const [kind, setKind] = useState<"staff" | "trainer" | "member" | "owner">("staff");
  const staffRoles = roles.data?.filter((r) => r.template_key !== "owner" && r.template_key !== "member" && r.template_key !== "trainer") ?? [];
  const close = () => {
    invite.reset();
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} title="Invite someone" description="They get an email link (valid 7 days) to set a password and join.">
      {invite.isSuccess ? (
        <div className="space-y-4">
          <Alert tone="success">
            Invitation sent to {invite.data.email}. It appears under Invitations until accepted.
          </Alert>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => invite.reset()}>
              Invite another
            </Button>
            <Button onClick={close}>Done</Button>
          </div>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const roleId = String(f.get("role_id") ?? "");
            invite.mutate({
              email: String(f.get("email")).trim(),
              full_name: String(f.get("full_name")).trim(),
              kind,
              role_id: kind === "staff" && roleId ? roleId : null,
            });
          }}
        >
          {invite.error && (
            <Alert tone="danger">
              {errorText(invite.error)}
              {invite.error instanceof ApiError && invite.error.code === "USAGE_LIMIT_REACHED" && " See Plan & usage."}
            </Alert>
          )}
          <FormField label="Full name" name="full_name" required />
          <FormField label="Email" name="email" type="email" required />
          <Field label="Joins as">
            {(id) => (
              <Select id={id} value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
                <option value="staff">Staff</option>
                <option value="trainer">Trainer</option>
                <option value="member">Member (app access)</option>
                {me?.gym?.kind === "owner" && <option value="owner">Co-owner</option>}
              </Select>
            )}
          </Field>
          {kind === "staff" && (
            <Field label="Role" hint="You can only give roles within your own access.">
              {(id, d) => (
                <Select id={id} aria-describedby={d} name="role_id" defaultValue={staffRoles.find((r) => r.template_key === "front_desk")?.id}>
                  {staffRoles.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={invite.isPending}>
              {invite.isPending ? "Sending…" : "Send invitation"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

// --- roles ---------------------------------------------------------------------------------

function RolesTab({ canManage }: { canManage: boolean }) {
  const { data, error, isPending, refetch } = useRoles();
  const remove = useDeleteRole();
  const [editing, setEditing] = useState<{ role?: Role; base?: Role } | null>(null);
  if (isPending) return <Skeleton className="h-64" />;
  if (error) return <ErrorState error={error} title="Couldn't load roles" onRetry={() => void refetch()} />;
  return (
    <div className="space-y-4">
      {canManage && (
        <div className="flex justify-end">
          <Button variant="secondary" onClick={() => setEditing({})}>
            <Plus aria-hidden /> Custom role
          </Button>
        </div>
      )}
      {remove.error && <Alert tone="danger">{errorText(remove.error)}</Alert>}
      <div className="grid gap-4 md:grid-cols-2">
        {data.map((r) => (
          <Card key={r.id}>
            <CardHeader className="flex-row items-start justify-between gap-2">
              <div>
                <CardTitle className="flex items-center gap-2">
                  {r.is_system ? <Lock aria-hidden className="size-4 text-text-muted" /> : <ShieldCheck aria-hidden className="size-4 text-accent-text" />}
                  {r.name}
                </CardTitle>
                <CardDescription>{r.description ?? (r.is_system ? "Built-in role" : "Custom role")}</CardDescription>
              </div>
              {canManage && (
                <div className="flex shrink-0 gap-1">
                  {r.template_key !== "owner" && r.template_key !== "member" && (
                    <Button size="icon" variant="ghost" aria-label={`Copy ${r.name} into a new role`} onClick={() => setEditing({ base: r })}>
                      <Copy />
                    </Button>
                  )}
                  {!r.is_system && (
                    <>
                      <Button size="icon" variant="ghost" aria-label={`Edit ${r.name}`} onClick={() => setEditing({ role: r })}>
                        <Pencil />
                      </Button>
                      <Button size="icon" variant="ghost" aria-label={`Delete ${r.name}`} disabled={remove.isPending} onClick={() => remove.mutate(r.id)}>
                        <Trash2 />
                      </Button>
                    </>
                  )}
                </div>
              )}
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <p className="text-text-muted">
                {r.member_count} {r.member_count === 1 ? "person" : "people"} · {r.template_key === "owner" ? "every permission" : `${r.permissions.length} permissions`}
              </p>
              {r.template_key !== "owner" && r.permissions.length > 0 && (
                <ul className="flex flex-wrap gap-1">
                  {r.permissions.map((p) => (
                    <li key={p}>
                      <Badge tone="neutral">{p}</Badge>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
      <RoleDialog state={editing} onClose={() => setEditing(null)} />
    </div>
  );
}

function RoleDialog({ state, onClose }: { state: { role?: Role; base?: Role } | null; onClose: () => void }) {
  const { me } = useAuth();
  const catalog = usePermissionCatalog(state !== null);
  const save = useSaveRole();
  const role = state?.role;
  const preset = new Set(role?.permissions ?? state?.base?.permissions ?? []);
  const grouped = (catalog.data ?? []).reduce<Record<string, Permission[]>>((acc, p) => {
    (acc[p.module] ??= []).push(p);
    return acc;
  }, {});
  const close = () => {
    save.reset();
    onClose();
  };
  const locked = save.error instanceof ApiError && save.error.code === "FEATURE_NOT_IN_PLAN";

  return (
    <Dialog
      open={state !== null}
      onClose={close}
      title={role ? `Edit ${role.name}` : state?.base ? `New role from ${state.base.name}` : "New custom role"}
      description="People with this role get exactly these permissions. You can only include permissions you have."
      className="max-w-2xl"
    >
      {state && (
        <form
          key={role?.id ?? state.base?.id ?? "new"}
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            save.mutate(
              {
                id: role?.id,
                body: {
                  name: String(f.get("name")).trim(),
                  description: String(f.get("description")).trim() || null,
                  permissions: f.getAll("perm").map(String),
                },
              },
              { onSuccess: close },
            );
          }}
        >
          {save.error && (
            <Alert tone="danger">
              {locked ? "Custom roles aren't included in this gym's plan. Upgrade the plan to create them." : errorText(save.error)}
            </Alert>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField label="Name" name="name" required minLength={2} defaultValue={role?.name ?? (state.base ? `${state.base.name} (custom)` : "")} />
            <FormField label="Description" name="description" defaultValue={role?.description ?? ""} />
          </div>
          {catalog.isPending ? (
            <Skeleton className="h-48" />
          ) : (
            <div className="max-h-80 space-y-4 overflow-y-auto pr-1">
              {Object.entries(grouped).map(([module, perms]) => (
                <fieldset key={module} className="space-y-1.5">
                  <legend className="text-xs font-semibold uppercase tracking-wide text-text-muted">{humanize(module)}</legend>
                  {perms.map((p) => {
                    const mine = me?.permissions.includes(p.key) ?? false;
                    return (
                      <label key={p.key} className={cn("flex items-start gap-2 text-sm", !mine && "opacity-50")}>
                        <input
                          type="checkbox"
                          name="perm"
                          value={p.key}
                          disabled={!mine}
                          defaultChecked={preset.has(p.key)}
                          className="mt-0.5 size-4 accent-lime-strong"
                        />
                        <span>
                          {p.description} <code className="text-xs text-text-muted">{p.key}</code>
                        </span>
                      </label>
                    );
                  })}
                </fieldset>
              ))}
            </div>
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save role"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
