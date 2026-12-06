"use client";

import { ArrowDown, ArrowLeft, ArrowUp, FileDown, FileText } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PageHeader, Pagination, Table, Td, Th } from "@/components/data/data";
import { ErrorState } from "@/components/states/error-state";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/controls";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatDateTime, humanize, statusTone } from "@/lib/format";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";

import {
  basePath,
  reportError,
  useCreateExport,
  useReportCatalog,
  useReportData,
  type ReportColumn,
  type ReportData,
  type ReportDef,
  type ReportFilter,
  type ReportScope,
} from "./api";
import { ExportsPanel } from "./exports-panel";

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return d;
};

function defaults(r: ReportDef): Record<string, string> {
  const out: Record<string, string> = {};
  for (const f of r.filters) {
    if (f.kind === "date_range") {
      if (f.default_days) {
        out.from = iso(daysAgo(f.default_days - 1));
        out.to = iso(new Date());
      }
    } else if (f.default) out[f.key] = f.default;
  }
  return out;
}

function presets(): [string, string, string][] {
  const now = new Date();
  const monthStart = new Date(now.getFullYear(), now.getMonth(), 1);
  const lastStart = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const lastEnd = new Date(now.getFullYear(), now.getMonth(), 0);
  return [
    ["Last 7 days", iso(daysAgo(6)), iso(now)],
    ["Last 30 days", iso(daysAgo(29)), iso(now)],
    ["This month", iso(monthStart), iso(now)],
    ["Last month", iso(lastStart), iso(lastEnd)],
    ["This year", iso(new Date(now.getFullYear(), 0, 1)), iso(now)],
  ];
}

export function ReportView({ scope, reportKey }: { scope: ReportScope; reportKey: string }) {
  const catalog = useReportCatalog(scope);
  if (catalog.isPending) return <Skeleton className="h-96" />;
  if (catalog.error) return <ErrorState error={catalog.error} title="Couldn't load the report" onRetry={() => void catalog.refetch()} />;
  const report = catalog.data.reports.find((r) => r.key === reportKey);
  if (!report) return <ErrorState error={new Error("Report not found")} title="Report not found" />;
  return <ReportScreen key={report.key} scope={scope} report={report} canExport={catalog.data.can_export} />;
}

function ReportScreen({ scope, report, canExport }: { scope: ReportScope; report: ReportDef; canExport: boolean }) {
  const [params, setParams] = useState<Record<string, string>>(() => defaults(report));
  const [sort, setSort] = useState<{ key: string | null; desc: boolean }>({ key: report.default_sort ?? null, desc: report.default_desc });
  const [page, setPage] = useState(1);
  const query = { params, sort: sort.key, desc: sort.desc, page, page_size: 50 };
  const { data, error, isPending, isFetching } = useReportData(scope, report.key, query, report.available);
  const exporter = useCreateExport(scope, report.key);

  const set = (key: string, value: string) => {
    setPage(1);
    setParams((p) => {
      const next = { ...p };
      if (value) next[key] = value;
      else delete next[key];
      return next;
    });
  };
  const toggleSort = (key: string) => {
    setPage(1);
    setSort((s) => (s.key === key ? { key, desc: !s.desc } : { key, desc: false }));
  };

  return (
    <div className="space-y-5">
      <Link href={basePath(scope)} className="inline-flex items-center gap-1 text-sm text-text-muted hover:text-text">
        <ArrowLeft aria-hidden className="size-4" /> All reports
      </Link>
      <PageHeader
        title={report.title}
        description={report.description}
        actions={
          canExport && report.available ? (
            <div className="flex gap-2">
              <Button variant="secondary" disabled={exporter.isPending} onClick={() => exporter.mutate({ ...query, format: "csv" })}>
                <FileDown aria-hidden /> CSV
              </Button>
              {report.pdf && (
                <Button variant="secondary" disabled={exporter.isPending} onClick={() => exporter.mutate({ ...query, format: "pdf" })}>
                  <FileText aria-hidden /> PDF
                </Button>
              )}
            </div>
          ) : undefined
        }
      />
      {!report.available ? (
        <Alert tone="info">{report.unavailable_reason}</Alert>
      ) : (
        <div className={cn("grid gap-5", canExport && "xl:grid-cols-[minmax(0,1fr)_18rem]")}>
          <div className="min-w-0 space-y-4">
            <Filters report={report} params={params} onChange={set} onRange={(from, to) => setParams((p) => ({ ...p, from, to }))} />
            {exporter.error && <Alert tone="danger">{reportError(exporter.error)}</Alert>}
            {exporter.isSuccess && <Alert tone="success">Your export is being prepared. It appears under Downloads when ready.</Alert>}
            {isPending ? (
              <Skeleton className="h-96" />
            ) : error ? (
              <ErrorState error={error} title="Couldn't run the report" />
            ) : (
              <Results data={data} sort={sort} onSort={toggleSort} onPage={setPage} fetching={isFetching} />
            )}
          </div>
          {canExport && <ExportsPanel scope={scope} reportKey={report.key} />}
        </div>
      )}
    </div>
  );
}

function Filters({
  report,
  params,
  onChange,
  onRange,
}: {
  report: ReportDef;
  params: Record<string, string>;
  onChange: (key: string, value: string) => void;
  onRange: (from: string, to: string) => void;
}) {
  if (report.filters.length === 0) return null;
  return (
    <Card className="flex flex-wrap items-end gap-3 p-3">
      {report.filters.map((f) =>
        f.kind === "date_range" ? (
          <DateRange key="range" f={f} params={params} onChange={onChange} onRange={onRange} />
        ) : (
          <label key={f.key} className="space-y-1 text-xs font-medium text-text-muted">
            <span className="block">{f.label}</span>
            <Select value={params[f.key] ?? ""} onChange={(e) => onChange(f.key, e.target.value)} className="w-auto min-w-36">
              {!f.default && <option value="">All</option>}
              {f.options.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </Select>
          </label>
        ),
      )}
    </Card>
  );
}

function DateRange({
  f,
  params,
  onChange,
  onRange,
}: {
  f: ReportFilter;
  params: Record<string, string>;
  onChange: (key: string, value: string) => void;
  onRange: (from: string, to: string) => void;
}) {
  const matched = presets().find(([, a, b]) => a === params.from && b === params.to)?.[0] ?? "";
  return (
    <>
      <label className="space-y-1 text-xs font-medium text-text-muted">
        <span className="block">{f.label}</span>
        <Select
          value={matched}
          className="w-auto"
          onChange={(e) => {
            const p = presets().find(([label]) => label === e.target.value);
            if (p) onRange(p[1], p[2]);
            else if (!f.default_days) {
              onChange("from", "");
              onChange("to", "");
            }
          }}
        >
          <option value="">{params.from ? "Custom" : "Any time"}</option>
          {presets().map(([label]) => (
            <option key={label}>{label}</option>
          ))}
        </Select>
      </label>
      <label className="space-y-1 text-xs font-medium text-text-muted">
        <span className="block">From</span>
        <Input type="date" value={params.from ?? ""} max={params.to} onChange={(e) => onChange("from", e.target.value)} className="w-auto" />
      </label>
      <label className="space-y-1 text-xs font-medium text-text-muted">
        <span className="block">To</span>
        <Input type="date" value={params.to ?? ""} min={params.from} onChange={(e) => onChange("to", e.target.value)} className="w-auto" />
      </label>
    </>
  );
}

function formatCell(col: ReportColumn, row: Record<string, unknown>, currency: string | null | undefined) {
  const v = row[col.key];
  if (v === null || v === undefined || v === "") return <span className="text-text-muted">–</span>;
  switch (col.kind) {
    case "money": {
      const cur = (col.currency_key ? (row[col.currency_key] as string | undefined) : undefined) ?? currency ?? "INR";
      return formatMoney(Number(v), cur);
    }
    case "date":
      return formatDate(String(v));
    case "datetime":
      return formatDateTime(String(v));
    case "percent":
      return `${Number(v).toFixed(1)}%`;
    case "number":
      return Number(v).toLocaleString("en-IN");
    case "status":
      return <Badge tone={statusTone(String(v))}>{humanize(String(v))}</Badge>;
    default:
      return String(v);
  }
}

function summaryValue(s: ReportData["summary"][number], currency: string | null | undefined): string {
  if (s.value === null || s.value === undefined) return "–";
  if (s.kind === "money") return formatMoney(Number(s.value), s.currency ?? currency ?? "INR");
  if (s.kind === "percent") return `${Number(s.value).toFixed(1)}%`;
  if (typeof s.value === "number") return s.value.toLocaleString("en-IN");
  return String(s.value);
}

function Results({
  data,
  sort,
  onSort,
  onPage,
  fetching,
}: {
  data: ReportData;
  sort: { key: string | null; desc: boolean };
  onSort: (key: string) => void;
  onPage: (p: number) => void;
  fetching: boolean;
}) {
  const numeric = (c: ReportColumn) => c.kind === "money" || c.kind === "number" || c.kind === "percent";
  return (
    <div className={cn("space-y-4 transition-opacity", fetching && "opacity-60")}>
      {data.summary.length > 0 && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {data.summary.map((s) => (
            <Card key={s.label} className="p-4">
              <p className="text-xs text-text-muted">{s.label}</p>
              <p className="tabular mt-1 text-xl font-bold">{summaryValue(s, data.currency)}</p>
            </Card>
          ))}
        </div>
      )}
      {data.truncated && <Alert tone="info">Only the first 10,000 rows are included. Narrow the filters to see everything.</Alert>}
      {data.total === 0 ? (
        <p className="py-12 text-center text-sm text-text-muted">Nothing matches these filters.</p>
      ) : (
        <>
          <div className="overflow-x-auto">
            <Table>
              <thead>
                <tr>
                  {data.columns.map((c) => (
                    <Th key={c.key} className={cn("whitespace-nowrap", numeric(c) && "text-right")} aria-sort={data.sort === c.key ? (data.desc ? "descending" : "ascending") : undefined}>
                      <button type="button" onClick={() => onSort(c.key)} className="inline-flex items-center gap-1 hover:text-text">
                        {c.label}
                        {sort.key === c.key && (sort.desc ? <ArrowDown aria-hidden className="size-3" /> : <ArrowUp aria-hidden className="size-3" />)}
                      </button>
                    </Th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row, i) => (
                  <tr key={i}>
                    {data.columns.map((c) => (
                      <Td key={c.key} className={cn("whitespace-nowrap text-sm", numeric(c) && "tabular text-right")}>
                        {formatCell(c, row, data.currency)}
                      </Td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
          <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={onPage} />
        </>
      )}
      {data.notes.map((n) => (
        <p key={n} className="text-xs text-text-muted">
          {n}
        </p>
      ))}
    </div>
  );
}
