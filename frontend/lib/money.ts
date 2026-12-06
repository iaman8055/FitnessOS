/** Money is integer minor units + ISO currency everywhere (ADR-009). */
export function formatMoney(minor: number, currency: string): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency, minimumFractionDigits: minor % 100 === 0 ? 0 : 2 }).format(
    minor / 100,
  );
}

/** "1,499.50" → 149950. Returns null for anything that isn't a non-negative amount with ≤ 2 decimals. */
export function parseMoney(input: string): number | null {
  const clean = input.replace(/[,\s₹]/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
  const [whole, frac = ""] = clean.split(".");
  return Number(whole) * 100 + Number(frac.padEnd(2, "0"));
}

export const INTERVAL_LABEL: Record<string, string> = { month: "per month", quarter: "per quarter", year: "per year" };
