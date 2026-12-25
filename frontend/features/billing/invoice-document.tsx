"use client";

import { ArrowLeft, Mail, MessageCircle, Printer } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { ErrorState } from "@/components/states/error-state";
import { QuoteLoader } from "@/components/states/quote-loader";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { FormField } from "@/components/forms/form-field";
import { ApiError } from "@/lib/api/errors";
import { humanize } from "@/lib/format";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";

import {
  useInvoiceDocument,
  useSendInvoiceEmail,
  type InvoiceDocument,
} from "./api";
import { PaymentDialog, VoidDialog } from "./invoices-view";

const dateIn = (tz: string) =>
  new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: tz,
  });
const plainDate = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
/** "2026-12-07" (a calendar day, no time zone) → "7 Dec 2026". */
const day = (iso: string | null | undefined) =>
  iso ? plainDate.format(new Date(`${iso}T00:00:00Z`)) : "—";

function errorText(e: unknown) {
  return e instanceof ApiError ? e.detail : "Something went wrong. Try again.";
}

function statusOf(doc: InvoiceDocument): { label: string; cls: string } {
  const i = doc.invoice;
  if (i.status === "paid")
    return { label: "Paid", cls: "border-success text-success" };
  if (i.status === "void")
    return { label: "Void", cls: "border-text-muted text-text-muted" };
  if (i.overdue) return { label: "Overdue", cls: "border-danger text-danger" };
  if (i.paid_minor > 0)
    return { label: "Part paid", cls: "border-warning text-warning" };
  return { label: "Unpaid", cls: "border-info text-info" };
}

/** WhatsApp click-to-chat to the owner's phone with a short invoice message. */
function whatsappUrl(doc: InvoiceDocument, phone: string): string {
  const i = doc.invoice;
  const due = dateIn(doc.timezone).format(new Date(i.due_at));
  const balance = Math.max(i.total_minor - i.paid_minor, 0);
  const lines = [
    `Hi ${doc.owner_name ?? doc.customer.name},`,
    "",
    `Your ${doc.seller.name} invoice *${i.number}* for ${doc.customer.name}:`,
    `Period: ${day(i.period_start)} – ${day(i.period_end)}`,
    `Amount: *${formatMoney(i.total_minor, i.currency)}*`,
    i.status === "paid"
      ? "Status: Paid. Thank you!"
      : `Due: ${due} (balance ${formatMoney(balance, i.currency)})`,
    "",
    `View invoice: ${doc.gym_url}`,
  ];
  const digits = phone.replace(/[^0-9]/g, "");
  return `https://wa.me/${digits}?text=${encodeURIComponent(lines.join("\n"))}`;
}

/** The printable invoice itself (A4-friendly; the page chrome is hidden when printing). */
export function InvoiceSheet({ doc }: { doc: InvoiceDocument }) {
  const i = doc.invoice;
  const fmt = dateIn(doc.timezone);
  const status = statusOf(doc);
  const balance = Math.max(i.total_minor - i.paid_minor, 0);
  return (
    <article className="invoice-sheet mx-auto max-w-3xl rounded-lg border border-border bg-white p-8 text-[#101312] shadow-sm print:max-w-none print:rounded-none print:border-0 print:p-0 print:shadow-none sm:p-10">
      <header className="flex flex-wrap items-start justify-between gap-6 border-b border-[#e3e5e0] pb-6">
        <div>
          <div className="flex items-center gap-2">
            <span className="flex size-9 items-center justify-center rounded-md bg-[#c6f432] font-display text-base font-extrabold">
              {doc.seller.name.slice(0, 1)}
            </span>
            <span className="font-display text-lg font-extrabold">
              {doc.seller.name}
            </span>
          </div>
          <div className="mt-3 space-y-0.5 text-sm text-[#5f6663]">
            {(doc.seller.address ?? []).map((l) => (
              <p key={l}>{l}</p>
            ))}
            {doc.seller.tax_id && <p>Tax ID: {doc.seller.tax_id}</p>}
            {doc.seller.email && <p>{doc.seller.email}</p>}
          </div>
        </div>
        <div className="text-right">
          <p className="font-display text-3xl font-extrabold tracking-tight">
            INVOICE
          </p>
          <p className="mt-1 font-mono text-sm">{i.number}</p>
          <span
            className={cn(
              "mt-3 inline-block rounded-md border-2 px-3 py-1 text-sm font-bold uppercase tracking-wide",
              status.cls,
            )}
          >
            {status.label}
          </span>
        </div>
      </header>

      <section className="grid gap-6 py-6 sm:grid-cols-2">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-[#5f6663]">
            Bill to
          </p>
          <p className="mt-1 font-semibold">
            {doc.customer.legal_name || doc.customer.name}
          </p>
          {doc.customer.legal_name &&
            doc.customer.legal_name !== doc.customer.name && (
              <p className="text-sm">{doc.customer.name}</p>
            )}
          <div className="mt-1 space-y-0.5 text-sm text-[#5f6663]">
            {(doc.customer.address ?? []).map((l) => (
              <p key={l}>{l}</p>
            ))}
            {doc.customer.email && <p>{doc.customer.email}</p>}
            {doc.customer.phone && <p>{doc.customer.phone}</p>}
          </div>
        </div>
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm sm:justify-self-end">
          <dt className="text-[#5f6663]">Issue date</dt>
          <dd className="text-right font-medium">
            {fmt.format(new Date(i.issued_at))}
          </dd>
          <dt className="text-[#5f6663]">Due date</dt>
          <dd className="text-right font-medium">
            {fmt.format(new Date(i.due_at))}
          </dd>
          <dt className="text-[#5f6663]">Billing period</dt>
          <dd className="text-right font-medium">
            {day(i.period_start)} – {day(i.period_end)}
          </dd>
          {i.paid_at && (
            <>
              <dt className="text-[#5f6663]">Paid on</dt>
              <dd className="text-right font-medium">
                {fmt.format(new Date(i.paid_at))}
              </dd>
            </>
          )}
        </dl>
      </section>

      <table className="w-full text-sm">
        <thead>
          <tr className="border-y border-[#e3e5e0] text-left text-xs uppercase tracking-wide text-[#5f6663]">
            <th className="py-2.5 font-semibold">Description</th>
            <th className="w-16 py-2.5 text-right font-semibold">Qty</th>
            <th className="w-32 py-2.5 text-right font-semibold">Rate</th>
            <th className="w-32 py-2.5 text-right font-semibold">Amount</th>
          </tr>
        </thead>
        <tbody>
          {i.line_items.map((li, n) => (
            <tr key={n} className="border-b border-[#e3e5e0]">
              <td className="py-3 pr-4">{String(li.description ?? "")}</td>
              <td className="tabular py-3 text-right">
                {String(li.quantity ?? 1)}
              </td>
              <td className="tabular py-3 text-right">
                {formatMoney(
                  Number(li.unit_amount_minor ?? li.amount_minor ?? 0),
                  i.currency,
                )}
              </td>
              <td className="tabular py-3 text-right">
                {formatMoney(Number(li.amount_minor ?? 0), i.currency)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="mt-4 flex justify-end">
        <dl className="w-full max-w-xs space-y-1.5 text-sm">
          <Row
            label="Subtotal"
            value={formatMoney(i.subtotal_minor, i.currency)}
          />
          {i.tax_minor > 0 && (
            <Row
              label={`${i.tax_label ?? "Tax"} (${i.tax_rate_bp / 100}%)`}
              value={formatMoney(i.tax_minor, i.currency)}
            />
          )}
          <div className="border-t border-[#101312] pt-2">
            <Row
              label="Total"
              value={formatMoney(i.total_minor, i.currency)}
              strong
            />
          </div>
          {i.paid_minor > 0 && (
            <Row
              label="Paid"
              value={`− ${formatMoney(i.paid_minor, i.currency)}`}
            />
          )}
          {i.status !== "void" && (
            <div className="rounded-md bg-[#f4f5f2] px-3 py-2">
              <Row
                label="Balance due"
                value={formatMoney(balance, i.currency)}
                strong
              />
            </div>
          )}
        </dl>
      </div>

      {doc.payments.length > 0 && (
        <section className="mt-8">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#5f6663]">
            Payments received
          </p>
          <ul className="mt-2 divide-y divide-[#e3e5e0] text-sm">
            {doc.payments.map((p, n) => (
              <li key={n} className="flex justify-between py-2">
                <span>
                  {fmt.format(new Date(p.received_at))} · {humanize(p.method)}
                  {p.reference ? ` · ${p.reference}` : ""}
                </span>
                <span className="tabular font-medium">
                  {formatMoney(p.amount_minor, i.currency)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {i.status === "void" && i.void_reason && (
        <p className="mt-6 rounded-md border border-[#e3e5e0] p-3 text-sm">
          Voided: {i.void_reason}
        </p>
      )}

      <footer className="mt-10 border-t border-[#e3e5e0] pt-4 text-center text-xs text-[#5f6663]">
        Thank you for choosing {doc.seller.name}. This is a computer-generated
        invoice.
      </footer>
    </article>
  );
}

function Row({
  label,
  value,
  strong,
}: {
  label: string;
  value: string;
  strong?: boolean;
}) {
  return (
    <div
      className={cn(
        "flex justify-between gap-4",
        strong && "text-base font-bold",
      )}
    >
      <dt className={strong ? "" : "text-[#5f6663]"}>{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}

/** Invoice page: the sheet plus print/share (and, for platform admins, payment) actions. */
export function InvoicePage({
  scope,
  invoiceId,
}: {
  scope: "platform" | "gym";
  invoiceId: string;
}) {
  const {
    data: doc,
    error,
    isPending,
    refetch,
  } = useInvoiceDocument(scope, invoiceId);
  const [dialog, setDialog] = useState<
    null | "email" | "whatsapp" | "pay" | "void"
  >(null);
  const back = scope === "platform" ? "/platform/billing" : "/gym/plan";

  if (isPending)
    return <QuoteLoader label="Loading invoice" className="min-h-96" />;
  if (error)
    return (
      <ErrorState
        error={error}
        title="Couldn't load this invoice"
        onRetry={() => void refetch()}
      />
    );

  const i = doc.invoice;
  const phone = doc.owner_phone ?? doc.customer.phone;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <Link
          href={scope === "platform" ? `/platform/gyms/${i.gym_id}` : back}
          className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline"
        >
          <ArrowLeft aria-hidden className="size-4" />{" "}
          {scope === "platform" ? (i.gym_name ?? "Gym") : "Plan & usage"}
        </Link>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => window.print()}>
            <Printer aria-hidden /> Print / PDF
          </Button>
          {scope === "platform" && (
            <>
              <Button variant="secondary" onClick={() => setDialog("email")}>
                <Mail aria-hidden /> Email
              </Button>
              <Button
                variant="secondary"
                onClick={() =>
                  phone
                    ? window.open(whatsappUrl(doc, phone), "_blank", "noopener")
                    : setDialog("whatsapp")
                }
              >
                <MessageCircle aria-hidden /> WhatsApp
              </Button>
              {i.status === "issued" && (
                <>
                  <Button onClick={() => setDialog("pay")}>
                    Record payment
                  </Button>
                  <Button variant="ghost" onClick={() => setDialog("void")}>
                    Void
                  </Button>
                </>
              )}
            </>
          )}
        </div>
      </div>
      {scope === "platform" && (
        <p className="text-xs text-text-muted print:hidden">
          Share goes to {doc.owner_name ?? "the owner"}
          {doc.owner_email ? ` · ${doc.owner_email}` : ""}
          {phone ? ` · ${phone}` : " · no phone on file"}
        </p>
      )}
      <InvoiceSheet doc={doc} />

      {scope === "platform" && (
        <>
          <EmailDialog
            open={dialog === "email"}
            onClose={() => setDialog(null)}
            doc={doc}
          />
          <WhatsAppDialog
            open={dialog === "whatsapp"}
            onClose={() => setDialog(null)}
            doc={doc}
          />
          {dialog === "pay" && (
            <PaymentDialog
              invoice={i}
              onClose={() => {
                setDialog(null);
                void refetch();
              }}
            />
          )}
          {dialog === "void" && (
            <VoidDialog
              invoice={i}
              onClose={() => {
                setDialog(null);
                void refetch();
              }}
            />
          )}
        </>
      )}
    </div>
  );
}

function EmailDialog({
  open,
  onClose,
  doc,
}: {
  open: boolean;
  onClose: () => void;
  doc: InvoiceDocument;
}) {
  const send = useSendInvoiceEmail(doc.invoice.id);
  const fallback = doc.owner_email ?? doc.customer.email ?? "";
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    send.mutate(String(new FormData(e.currentTarget).get("to")).trim());
  };
  const close = () => {
    send.reset();
    onClose();
  };
  return (
    <Dialog
      open={open}
      onClose={close}
      title={`Email invoice ${doc.invoice.number}`}
      description="Sends the invoice with a link to view and print it."
    >
      {send.isSuccess ? (
        <div className="space-y-4">
          <Alert tone="success">Sent to {send.data.sent_to}.</Alert>
          <div className="flex justify-end">
            <Button onClick={close}>Done</Button>
          </div>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {send.error && <Alert tone="danger">{errorText(send.error)}</Alert>}
          <FormField
            label="Send to"
            name="to"
            type="email"
            defaultValue={fallback}
            required
            hint={doc.owner_name ? `Owner: ${doc.owner_name}` : undefined}
          />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" disabled={send.isPending}>
              {send.isPending ? "Sending…" : "Send email"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

/** Only shown when no phone is on file: ask for one, then open WhatsApp. */
function WhatsAppDialog({
  open,
  onClose,
  doc,
}: {
  open: boolean;
  onClose: () => void;
  doc: InvoiceDocument;
}) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Share on WhatsApp"
      description="There's no phone number for this gym's owner. Enter one to open WhatsApp with the invoice message."
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const phone = String(
            new FormData(e.currentTarget).get("phone"),
          ).trim();
          window.open(
            whatsappUrl(
              doc,
              phone.startsWith("+") || phone.length > 10
                ? phone
                : `+91${phone}`,
            ),
            "_blank",
            "noopener",
          );
          onClose();
        }}
      >
        <FormField
          label="WhatsApp number"
          name="phone"
          type="tel"
          placeholder="+91 98765 43210"
          required
        />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit">Open WhatsApp</Button>
        </div>
      </form>
    </Dialog>
  );
}
