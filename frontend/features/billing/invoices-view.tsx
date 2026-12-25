"use client";

import { Receipt, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PageHeader, Pagination, Table, Td, Th } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { EmptyState } from "@/components/states/empty-state";
import { QuoteLoader } from "@/components/states/quote-loader";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Dialog } from "@/components/ui/dialog";
import { ApiError } from "@/lib/api/errors";
import { formatDate } from "@/lib/format";
import { formatMoney, parseMoney } from "@/lib/money";

import {
  useInvoices,
  useRecordPayment,
  useRunLifecycle,
  useVoidInvoice,
  type Invoice,
} from "./api";

type StatusFilter = "issued" | "paid" | "void" | "overdue" | "";
const errorText = (e: unknown) =>
  e instanceof ApiError ? e.detail : "Something went wrong. Try again.";

export function invoiceBadge(i: Invoice) {
  if (i.status === "issued" && i.overdue)
    return <Badge tone="danger">Overdue</Badge>;
  if (i.status === "issued")
    return (
      <Badge tone="info">{i.paid_minor > 0 ? "Part paid" : "Unpaid"}</Badge>
    );
  if (i.status === "paid") return <Badge tone="success">Paid</Badge>;
  return <Badge tone="neutral">Void</Badge>;
}

export function InvoicesView() {
  const [status, setStatus] = useState<StatusFilter>("");
  const [page, setPage] = useState(1);
  const { data, error, isPending, refetch } = useInvoices({
    status: status || undefined,
    page,
  });
  const lifecycle = useRunLifecycle();
  const [paying, setPaying] = useState<Invoice | null>(null);
  const [voiding, setVoiding] = useState<Invoice | null>(null);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Billing"
        description="Platform invoices are issued automatically at each billing period. Record payments here as they arrive."
        actions={
          <Button
            variant="secondary"
            disabled={lifecycle.isPending}
            onClick={() => lifecycle.mutate()}
          >
            <RefreshCw aria-hidden />{" "}
            {lifecycle.isPending ? "Running…" : "Run lifecycle now"}
          </Button>
        }
      />
      {lifecycle.data && (
        <Alert tone="success">
          Lifecycle run: {lifecycle.data.renewed} renewed,{" "}
          {lifecycle.data.trials_converted} trials converted,{" "}
          {lifecycle.data.trials_expired} trials expired,{" "}
          {lifecycle.data.past_due} past due, {lifecycle.data.expired} expired,{" "}
          {lifecycle.data.cancelled} cancelled
          {lifecycle.data.errors.length
            ? ` · ${lifecycle.data.errors.length} errors (see logs)`
            : ""}
          .
        </Alert>
      )}
      <Select
        aria-label="Filter invoices"
        className="sm:w-56"
        value={status}
        onChange={(e) => {
          setStatus(e.target.value as StatusFilter);
          setPage(1);
        }}
      >
        <option value="">All invoices</option>
        <option value="issued">Unpaid</option>
        <option value="overdue">Overdue</option>
        <option value="paid">Paid</option>
        <option value="void">Void</option>
      </Select>
      {isPending ? (
        <QuoteLoader label="Loading invoices" />
      ) : error ? (
        <ErrorState
          error={error}
          title="Couldn't load invoices"
          onRetry={() => void refetch()}
        />
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={Receipt}
          title="No invoices"
          description="Invoices appear when a gym starts a paid period or renews."
        />
      ) : (
        <>
          <InvoiceTable
            invoices={data.items}
            showGym
            onPay={setPaying}
            onVoid={setVoiding}
          />
          <Pagination
            page={data.page}
            pageSize={data.page_size}
            total={data.total}
            onPage={setPage}
          />
        </>
      )}
      <PaymentDialog invoice={paying} onClose={() => setPaying(null)} />
      <VoidDialog invoice={voiding} onClose={() => setVoiding(null)} />
    </div>
  );
}

export function InvoiceTable({
  invoices,
  showGym = false,
  onPay,
  onVoid,
  basePath = "/platform/billing/invoices",
}: {
  invoices: Invoice[];
  showGym?: boolean;
  /** Where the invoice number links to (the platform or the gym's own invoice page). */
  basePath?: string;
  onPay?: (i: Invoice) => void;
  onVoid?: (i: Invoice) => void;
}) {
  return (
    <Table>
      <thead>
        <tr>
          <Th>Invoice</Th>
          {showGym && <Th>Gym</Th>}
          <Th>Period</Th>
          <Th className="text-right">Total</Th>
          <Th className="text-right">Paid</Th>
          <Th>Due</Th>
          <Th>Status</Th>
          {(onPay || onVoid) && <Th className="sr-only">Actions</Th>}
        </tr>
      </thead>
      <tbody>
        {invoices.map((i) => (
          <tr key={i.id}>
            <Td className="font-mono text-xs">
              <Link
                href={`${basePath}/${i.id}`}
                className="font-semibold text-accent-text underline-offset-2 hover:underline"
              >
                {i.number}
              </Link>
            </Td>
            {showGym && (
              <Td>
                <Link
                  href={`/platform/gyms/${i.gym_id}`}
                  className="hover:underline"
                >
                  {i.gym_name ?? String(i.bill_to.name ?? "")}
                </Link>
              </Td>
            )}
            <Td className="whitespace-nowrap text-text-muted">
              {i.period_start
                ? `${formatDate(i.period_start)} – ${formatDate(i.period_end)}`
                : "—"}
            </Td>
            <Td className="tabular text-right">
              {formatMoney(i.total_minor, i.currency)}
            </Td>
            <Td className="tabular text-right">
              {formatMoney(i.paid_minor, i.currency)}
            </Td>
            <Td className="whitespace-nowrap">{formatDate(i.due_at)}</Td>
            <Td>{invoiceBadge(i)}</Td>
            {(onPay || onVoid) && (
              <Td className="whitespace-nowrap text-right">
                {i.status === "issued" && onPay && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => onPay(i)}
                  >
                    Record payment
                  </Button>
                )}
                {i.status === "issued" && i.paid_minor === 0 && onVoid && (
                  <Button size="sm" variant="ghost" onClick={() => onVoid(i)}>
                    Void
                  </Button>
                )}
              </Td>
            )}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

export function PaymentDialog({
  invoice,
  onClose,
}: {
  invoice: Invoice | null;
  onClose: () => void;
}) {
  const record = useRecordPayment();
  // One key per dialog opening: a double-submit or retry replays instead of paying twice.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const outstanding = invoice ? invoice.total_minor - invoice.paid_minor : 0;
  const close = () => {
    record.reset();
    setKey(crypto.randomUUID());
    onClose();
  };
  return (
    <Dialog
      open={invoice !== null}
      onClose={close}
      title={`Record payment · ${invoice?.number ?? ""}`}
      description={
        invoice
          ? `Outstanding ${formatMoney(outstanding, invoice.currency)}`
          : undefined
      }
    >
      {invoice && (
        <form
          key={invoice.id}
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const amount = parseMoney(String(f.get("amount")));
            if (amount === null || amount <= 0) return;
            const received = String(f.get("received_at"));
            record.mutate(
              {
                invoiceId: invoice.id,
                idempotencyKey: key,
                body: {
                  amount_minor: amount,
                  method: f.get("method") as "bank_transfer",
                  reference: String(f.get("reference")).trim() || null,
                  received_at: received
                    ? new Date(`${received}T12:00:00`).toISOString()
                    : null,
                },
              },
              { onSuccess: close },
            );
          }}
        >
          {record.error && (
            <Alert tone="danger">{errorText(record.error)}</Alert>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <FormField
              label="Amount (₹)"
              name="amount"
              inputMode="decimal"
              required
              defaultValue={(outstanding / 100).toFixed(2)}
            />
            <Field label="Method">
              {(id) => (
                <Select id={id} name="method" defaultValue="bank_transfer">
                  <option value="bank_transfer">Bank transfer</option>
                  <option value="upi">UPI</option>
                  <option value="card">Card</option>
                  <option value="cheque">Cheque</option>
                  <option value="cash">Cash</option>
                  <option value="other">Other</option>
                </Select>
              )}
            </Field>
            <FormField label="Reference (UTR, cheque no.)" name="reference" />
            <FormField
              label="Received on"
              name="received_at"
              type="date"
              defaultValue={new Date().toISOString().slice(0, 10)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={record.isPending}>
              {record.isPending ? "Recording…" : "Record payment"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

export function VoidDialog({
  invoice,
  onClose,
}: {
  invoice: Invoice | null;
  onClose: () => void;
}) {
  const voidInvoice = useVoidInvoice();
  return (
    <Dialog
      open={invoice !== null}
      onClose={onClose}
      title={`Void ${invoice?.number ?? ""}?`}
      description="Voided invoices stay on record and can't be paid."
    >
      {invoice && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            const reason = String(
              new FormData(e.currentTarget).get("reason"),
            ).trim();
            voidInvoice.mutate(
              { invoiceId: invoice.id, reason },
              { onSuccess: onClose },
            );
          }}
        >
          {voidInvoice.error && (
            <Alert tone="danger">{errorText(voidInvoice.error)}</Alert>
          )}
          <Field label="Reason">
            {(id) => (
              <Textarea
                id={id}
                name="reason"
                required
                minLength={3}
                maxLength={500}
              />
            )}
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="destructive"
              disabled={voidInvoice.isPending}
            >
              Void invoice
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
