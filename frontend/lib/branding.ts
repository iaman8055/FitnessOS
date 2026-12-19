import type { CSSProperties } from "react";

const HEX = /^#[0-9a-f]{6}$/i;

/** WCAG relative luminance of a #rrggbb colour (0 = black, 1 = white). */
export function luminance(hex: string): number {
  const [r = 0, g = 0, b = 0] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function validBrandColor(hex: string | null | undefined): hex is string {
  return !!hex && HEX.test(hex);
}

/**
 * The gym's brand colour replaces lime as the accent when it is light enough to carry dark text
 * (KI-18); otherwise lime stays. --color-lime is resolved where Tailwind declares it, so both
 * names are overridden.
 */
export function brandStyle(
  hex: string | null | undefined,
): CSSProperties | undefined {
  if (!validBrandColor(hex)) return undefined;
  return luminance(hex) >= 0.35
    ? ({ "--lime": hex, "--color-lime": hex } as CSSProperties)
    : undefined;
}

/** Resolve an API-relative asset path (e.g. a gym logo URL) against the API origin. */
export function apiAsset(path: string | null | undefined): string | null {
  if (!path) return null;
  if (!path.startsWith("/")) return path; // absolute, blob: or data: URLs
  return `${process.env.NEXT_PUBLIC_API_ORIGIN ?? ""}${path}`;
}

/** Up to two initials for a monogram: "Pulse Fitness" -> "PF". */
export function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const letters =
    words.length > 1
      ? words[0]![0]! + words[1]![0]!
      : (words[0] ?? "?").slice(0, 2);
  return letters.toUpperCase();
}
