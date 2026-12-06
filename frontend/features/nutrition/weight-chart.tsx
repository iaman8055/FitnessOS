"use client";

import { useEffect, useRef, useState } from "react";

import { formatDate } from "@/lib/format";

type Point = { date: string; value: number };

const H = 180;
const PAD = { top: 12, right: 16, bottom: 24, left: 40 };

/**
 * Body weight over time: one series, so no legend (the heading names it). Thin 2px line,
 * recessive grid, crosshair + tooltip that snaps to the nearest measurement, and a table
 * view so no value depends on hovering.
 */
export function WeightChart({ points, unit = "kg", title = "Weight" }: { points: Point[]; unit?: string; title?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [hover, setHover] = useState<number | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => entry && setWidth(Math.max(240, entry.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const data = [...points].sort((a, b) => a.date.localeCompare(b.date));
  if (data.length < 2) {
    return <p className="text-sm text-text-muted">Log at least two weigh-ins to see a trend.</p>;
  }

  const t = data.map((p) => new Date(`${p.date}T00:00:00`).getTime());
  const t0 = t[0]!;
  const t1 = t[t.length - 1]!;
  const values = data.map((p) => p.value);
  const lo = Math.floor(Math.min(...values) - 1);
  const hi = Math.ceil(Math.max(...values) + 1);
  const innerW = width - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (ms: number) => PAD.left + (t1 === t0 ? innerW / 2 : ((ms - t0) / (t1 - t0)) * innerW);
  const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * innerH;
  const ticks = Array.from({ length: 4 }, (_, i) => lo + ((hi - lo) * i) / 3);
  const path = data.map((p, i) => `${i ? "L" : "M"}${x(t[i]!).toFixed(1)},${y(p.value).toFixed(1)}`).join("");
  const last = data.length - 1;
  const active = hover ?? null;

  const nearest = (px: number) => {
    let best = 0;
    for (let i = 1; i < data.length; i++) if (Math.abs(x(t[i]!) - px) < Math.abs(x(t[best]!) - px)) best = i;
    return best;
  };

  return (
    <figure className="space-y-2">
      <figcaption className="sr-only">
        {title} from {formatDate(data[0]!.date)} to {formatDate(data[last]!.date)}: {data[0]!.value} → {data[last]!.value} {unit}
      </figcaption>
      <div ref={ref} className="relative">
        <svg
          width={width}
          height={H}
          role="img"
          aria-label={`${title} trend`}
          className="block touch-none"
          onPointerMove={(e) => setHover(nearest(e.clientX - e.currentTarget.getBoundingClientRect().left))}
          onPointerLeave={() => setHover(null)}
        >
          {ticks.map((v) => (
            <g key={v}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} stroke="var(--border)" strokeWidth={1} />
              <text x={PAD.left - 6} y={y(v)} dy="0.32em" textAnchor="end" fontSize={11} fill="var(--text-muted)" className="tabular">
                {v.toFixed(0)}
              </text>
            </g>
          ))}
          <text x={PAD.left} y={H - 6} fontSize={11} fill="var(--text-muted)">
            {formatDate(data[0]!.date)}
          </text>
          <text x={width - PAD.right} y={H - 6} fontSize={11} textAnchor="end" fill="var(--text-muted)">
            {formatDate(data[last]!.date)}
          </text>
          <path d={path} fill="none" stroke="var(--accent-text)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {active !== null && (
            <line x1={x(t[active]!)} x2={x(t[active]!)} y1={PAD.top} y2={PAD.top + innerH} stroke="var(--text-muted)" strokeWidth={1} strokeDasharray="3 3" />
          )}
          {[active ?? last].map((i) => (
            <circle key={i} cx={x(t[i]!)} cy={y(data[i]!.value)} r={4.5} fill="var(--accent-text)" stroke="var(--surface)" strokeWidth={2} />
          ))}
          {active === null && (
            <text x={x(t[last]!)} y={y(data[last]!.value) - 10} textAnchor="end" fontSize={12} fontWeight={600} fill="var(--text)" className="tabular">
              {data[last]!.value} {unit}
            </text>
          )}
        </svg>
        {active !== null && (
          <div
            role="status"
            className="pointer-events-none absolute top-0 rounded-md border border-border bg-surface px-2 py-1 text-xs shadow-sm"
            style={{ left: Math.min(Math.max(x(t[active]!) - 50, 0), width - 110) }}
          >
            <p className="tabular font-semibold text-text">
              {data[active]!.value} {unit}
            </p>
            <p className="text-text-muted">{formatDate(data[active]!.date)}</p>
          </div>
        )}
      </div>
      <details className="text-xs text-text-muted">
        <summary className="cursor-pointer">Show as table</summary>
        <table className="mt-2 w-full text-left">
          <thead>
            <tr>
              <th className="py-1 font-medium">Date</th>
              <th className="py-1 text-right font-medium">{title} ({unit})</th>
            </tr>
          </thead>
          <tbody>
            {[...data].reverse().map((p) => (
              <tr key={p.date + p.value}>
                <td className="py-0.5">{formatDate(p.date)}</td>
                <td className="tabular py-0.5 text-right text-text">{p.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
