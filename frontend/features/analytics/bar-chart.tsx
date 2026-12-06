"use client";

import { useEffect, useRef, useState } from "react";

import { fmtAvg } from "./api";

export type Bar = { key: string; label: string; tick?: string; value: number; overlay?: number | null };

const H = 180;
const PAD = { top: 12, right: 8, bottom: 22, left: 32 };

/**
 * Vertical bars with an optional overlay series drawn as a 2px line with markers (e.g. "today so
 * far" over "usual"). Rounded 4px data-ends anchored to the baseline, 2px gaps, recessive grid,
 * per-bar hover/focus tooltip, legend when there are two series, and a table view.
 */
export function BarChart({
  data,
  valueLabel,
  overlayLabel,
  title,
  format = fmtAvg,
}: {
  data: Bar[];
  valueLabel: string;
  overlayLabel?: string;
  title: string;
  format?: (v: number) => string;
}) {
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

  const hasOverlay = data.some((d) => d.overlay != null);
  const max = Math.max(1, ...data.map((d) => Math.max(d.value, d.overlay ?? 0)));
  const nice = niceMax(max);
  const innerW = width - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const band = innerW / Math.max(1, data.length);
  const barW = Math.max(2, Math.min(28, band - 2));
  const x = (i: number) => PAD.left + i * band + (band - barW) / 2;
  const cx = (i: number) => PAD.left + i * band + band / 2;
  const y = (v: number) => PAD.top + innerH - (v / nice) * innerH;
  const ticks = [0, nice / 2, nice];
  const overlayPts = data.map((d, i) => (d.overlay != null ? `${cx(i).toFixed(1)},${y(d.overlay).toFixed(1)}` : null)).filter(Boolean);
  const active = hover !== null ? data[hover] : undefined;

  return (
    <figure className="space-y-2">
      <figcaption className="sr-only">{title}</figcaption>
      {hasOverlay && overlayLabel && (
        <div className="flex flex-wrap gap-4 text-xs text-text-muted" aria-hidden>
          <span className="flex items-center gap-1.5">
            <span className="h-3 w-3 rounded-[3px]" style={{ background: "var(--seq-3)" }} /> {valueLabel}
          </span>
          <span className="flex items-center gap-1.5">
            <svg width="18" height="10" aria-hidden>
              <line x1="0" x2="18" y1="5" y2="5" stroke="var(--text)" strokeWidth="2" />
              <circle cx="9" cy="5" r="3.5" fill="var(--text)" stroke="var(--surface)" strokeWidth="1.5" />
            </svg>
            {overlayLabel}
          </span>
        </div>
      )}
      <div ref={ref} className="relative">
        <svg width={width} height={H} role="img" aria-label={title} className="block" onPointerLeave={() => setHover(null)}>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} stroke="var(--border)" strokeWidth={1} />
              <text x={PAD.left - 6} y={y(v)} dy="0.32em" textAnchor="end" fontSize={11} fill="var(--text-muted)" className="tabular">
                {format(v)}
              </text>
            </g>
          ))}
          {data.map((d, i) => {
            const h = Math.max(0, y(0) - y(d.value));
            const r = Math.min(4, barW / 2, h);
            return (
              <g key={d.key}>
                {h > 0 && <path d={roundedTop(x(i), y(d.value), barW, h, r)} fill={hover === i ? "var(--seq-4)" : "var(--seq-3)"} />}
                {d.tick && (
                  <text x={cx(i)} y={H - 6} textAnchor="middle" fontSize={11} fill="var(--text-muted)">
                    {d.tick}
                  </text>
                )}
                <rect
                  x={PAD.left + i * band}
                  y={PAD.top}
                  width={band}
                  height={innerH}
                  fill="transparent"
                  tabIndex={0}
                  role="button"
                  aria-label={`${d.label}: ${valueLabel} ${format(d.value)}${d.overlay != null && overlayLabel ? `, ${overlayLabel} ${format(d.overlay)}` : ""}`}
                  onPointerEnter={() => setHover(i)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                  className="outline-none"
                />
              </g>
            );
          })}
          {overlayPts.length > 1 && <polyline points={overlayPts.join(" ")} fill="none" stroke="var(--text)" strokeWidth={2} strokeLinejoin="round" pointerEvents="none" />}
          {data.map((d, i) =>
            d.overlay != null ? <circle key={d.key} cx={cx(i)} cy={y(d.overlay)} r={hover === i ? 5 : 4} fill="var(--text)" stroke="var(--surface)" strokeWidth={2} pointerEvents="none" /> : null,
          )}
        </svg>
        {active && hover !== null && (
          <div
            role="status"
            className="pointer-events-none absolute top-0 rounded-md border border-border bg-surface px-2 py-1 text-xs shadow-sm"
            style={{ left: Math.min(Math.max(cx(hover) - 70, 0), width - 150) }}
          >
            <p className="font-medium text-text">{active.label}</p>
            <p className="text-text-muted">
              {valueLabel}: <span className="tabular text-text">{format(active.value)}</span>
            </p>
            {active.overlay != null && overlayLabel && (
              <p className="text-text-muted">
                {overlayLabel}: <span className="tabular text-text">{format(active.overlay)}</span>
              </p>
            )}
          </div>
        )}
      </div>
      <details className="text-xs text-text-muted">
        <summary className="cursor-pointer">Show as table</summary>
        <table className="mt-2 w-full text-left">
          <thead>
            <tr>
              <th className="py-1 font-medium" />
              <th className="py-1 text-right font-medium">{valueLabel}</th>
              {hasOverlay && overlayLabel && <th className="py-1 text-right font-medium">{overlayLabel}</th>}
            </tr>
          </thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.key}>
                <td className="py-0.5">{d.label}</td>
                <td className="tabular py-0.5 text-right text-text">{format(d.value)}</td>
                {hasOverlay && overlayLabel && <td className="tabular py-0.5 text-right text-text">{d.overlay != null ? format(d.overlay) : "—"}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

function niceMax(v: number): number {
  const p = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

function roundedTop(x: number, y: number, w: number, h: number, r: number): string {
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}
