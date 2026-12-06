import { ImageResponse } from "next/og";

/** App icons drawn at build time (no binary assets in the repo): lime tile with an "F". */
const VARIANTS = {
  "192": { size: 192, pad: 0, radius: 40, mono: false },
  "512": { size: 512, pad: 0, radius: 108, mono: false },
  maskable: { size: 512, pad: 0, radius: 0, mono: false }, // full-bleed; the OS applies the mask
  apple: { size: 180, pad: 0, radius: 0, mono: false },
  badge: { size: 96, pad: 0, radius: 0, mono: true }, // Android status-bar badge: white on clear
} as const;

type Variant = keyof typeof VARIANTS;

export const dynamic = "force-static";

export function generateStaticParams() {
  return Object.keys(VARIANTS).map((variant) => ({ variant }));
}

export async function GET(_: Request, { params }: { params: Promise<{ variant: string }> }) {
  const { variant } = await params;
  const v = VARIANTS[(variant in VARIANTS ? variant : "192") as Variant];
  const glyph = Math.round(v.size * (variant === "maskable" ? 0.42 : 0.58));
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: v.mono ? "transparent" : "#c7ff5e",
          borderRadius: v.radius,
          color: v.mono ? "#ffffff" : "#101312",
          fontSize: glyph,
          fontWeight: 800,
          letterSpacing: -4,
        }}
      >
        F
      </div>
    ),
    { width: v.size, height: v.size },
  );
}
