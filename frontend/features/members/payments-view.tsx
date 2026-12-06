"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { FileText, Receipt } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PageHeader, Pagination, StatCard, Table, Td, Th } from "@/components/data/data";
import { EmptyState } from "@/components/states/empty-state";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/controls";
import { Input, Label } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDateTime } from "@/lib/format";
import { formatMoney } from "@/lib/money";

import { memberKeys, METHOD_LABEL, openReceipt, type PaymentMethod } from "./api";

const today = () => new Date().toISOString().slice(0, 10);
const monthStart = () => `${today().slice(0, 8)}01`;

export function PaymentsView() {
  const { me } = useAuth();
  const [from, setFrom] = useState(monthStart);
  const [to, setTo] = useState(today);
  const [method, setMethod] = useState<PaymentMethod | "">("");
  const [page, setPage] = useState(1);
  const [receiptError, setReceiptError] = useState("");
  const range = from && to && from <= to;

  const payments = useQuery({
    queryKey: memberKeys.payments({ from, to, method, page }),
    enabled: Boolean(range),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/gym/payments", {
          params: { query: { from, to, method: method || undefined, page, page_size: 25 } },
        }),
      ),
  });
  const canReports = me?.permissions.includes("reports.read") ?? false;
  const payReport = useQuery({
    queryKey: memberKeys.reports({ kind: "payments", from, to }),
    enabled: Boolean(range) && canReports,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/reports/payments", { params: { query: { from, to } } })),
  });
  const memReport = useQuery({
    queryKey: memberKeys.reports({ kind: "memberships", from, to }),
    enabled: Boolean(range) && canReports,
    queryFn: async () => unwrap(await api.GET("/api/v1/gym/reports/memberships", { params: { query: { from, to } } })),
  });

  return (
    <div className="space-y-5">
      <PageHeader title="Payments" description="Collections, receipts and membership sales for a date range." />
      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-1.5">
          <Label htmlFor="from">From</Label>
          <Input id="from" type="date" className="w-40" value={from} max={to} onChange={(e) => { setFrom(e.target.value); setPage(1); }} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="to">To</Label>
          <Input id="to" type="date" className="w-40" value={to} min={from} onChange={(e) => { setTo(e.target.value); setPage(1); }} />
        </div>
        <Select aria-label="Payment method" className="w-44" value={method} onChange={(e) => { setMethod(e.target.value as PaymentMethod | ""); setPage(1); }}>
          <option value="">All methods</option>
          {Object.entries(METHOD_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </Select>
      </div>
      {!range && <Alert tone="danger">Choose a valid date range.</Alert>}

      {canReports && payReport.data && memReport.data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard label="Collected" value={formatMoney(payReport.data.collected_minor, payReport.data.currency)} hint={`${payReport.data.payments} payment(s)`} />
            <StatCard label="Memberships sold" value={memReport.data.sold} hint={`${memReport.data.renewals} renewal(s) · ${formatMoney(memReport.data.booked_minor, payReport.data.currency)} booked`} />
            <StatCard label="Outstanding now" value={formatMoney(memReport.data.outstanding_minor, payReport.data.currency)} hint="Across all members" />
            <StatCard
              label="Ending in 7 / 30 days"
              value={`${memReport.data.expiring_7_days} / ${memReport.data.expiring_30_days}`}
              hint={`${memReport.data.active_now} active members`}
            />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>By method</CardTitle>
              </CardHeader>
              <CardContent>
                {Object.keys(payReport.data.by_method).length === 0 ? (
                  <p className="text-sm text-text-muted">No payments in this range.</p>
                ) : (
                  <ul className="space-y-2 text-sm">
                    {Object.entries(payReport.data.by_method).map(([m, amount]) => (
                      <li key={m} className="flex justify-between">
                        <span>{METHOD_LABEL[m as PaymentMethod] ?? m}</span>
                        <span className="tabular font-medium">{formatMoney(amount, payReport.data.currency)}</span>
                      </li>
                    ))}
                    {payReport.data.voided > 0 && (
                      <li className="flex justify-between text-text-muted">
                        <span>Voided ({payReport.data.voided})</span>
                        <span className="tabular line-through">{formatMoney(payReport.data.voided_minor, payReport.data.currency)}</span>
                      </li>
                    )}
                  </ul>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Sales by plan</CardTitle>
              </CardHeader>
              <CardContent>
                {memReport.data.by_plan.length === 0 ? (
                  <p className="text-sm text-text-muted">No memberships sold in this range.</p>
                ) : (
                  <ul className="space-y-2 text-sm">
                    {memReport.data.by_plan.map((p) => (
                      <li key={p.plan_name} className="flex justify-between">
                        <span>
                          {p.plan_name} <span className="text-text-muted">× {p.count}</span>
                        </span>
                        <span className="tabular font-medium">{formatMoney(p.booked_minor, payReport.data.currency)}</span>
                      </li>
                    ))}
                    <li className="flex justify-between text-text-muted">
                      <span>Cancelled / ended in range</span>
                      <span>
                        {memReport.data.cancelled} / {memReport.data.ended}
                      </span>
                    </li>
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}

      {receiptError && <Alert tone="danger">{receiptError}</Alert>}
      {payments.isPending ? (
        <Skeleton className="h-64" />
      ) : payments.error ? (
        <ErrorState error={payments.error} title="Couldn't load payments" onRetry={() => void payments.refetch()} />
      ) : payments.data.items.length === 0 ? (
        <EmptyState icon={Receipt} title="No payments" description="Payments recorded in this range appear here." />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Receipt</Th>
                <Th>Member</Th>
                <Th>Date</Th>
                <Th>Method</Th>
                <Th className="text-right">Amount</Th>
                <Th className="sr-only">Receipt</Th>
              </tr>
            </thead>
            <tbody>
              {payments.data.items.map((p) => (
                <tr key={p.id} className={p.status === "void" ? "text-text-muted" : ""}>
                  <Td className="font-mono text-xs">
                    {p.receipt_no} {p.status === "void" && <Badge tone="neutral">Void</Badge>}
                  </Td>
                  <Td>
                    <Link href={`/gym/members/${p.member_id}`} className="hover:underline">
                      {p.member_name}
                    </Link>
                    <p className="text-xs text-text-muted">{p.member_code}</p>
                  </Td>
                  <Td className="whitespace-nowrap">{formatDateTime(p.paid_at)}</Td>
                  <Td>{METHOD_LABEL[p.method]}</Td>
                  <Td className={`tabular text-right ${p.status === "void" ? "line-through" : ""}`}>{formatMoney(p.amount_minor, p.currency)}</Td>
                  <Td className="text-right">
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => openReceipt("gym", p.id).catch((e: unknown) => setReceiptError(e instanceof ApiError ? e.detail : "Couldn't open the receipt."))}
                    >
                      <FileText aria-hidden /> PDF
                    </Button>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <Pagination page={payments.data.page} pageSize={payments.data.page_size} total={payments.data.total} onPage={setPage} />
        </>
      )}
    </div>
  );
}
