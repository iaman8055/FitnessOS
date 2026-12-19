"use client";

import Link from "next/link";
import { useState } from "react";

import { apiAsset, initials, luminance, validBrandColor } from "@/lib/branding";
import { cn } from "@/lib/utils";

type Size = "sm" | "md" | "lg";
const BOX: Record<Size, string> = {
  sm: "size-8 text-xs",
  md: "size-9 text-sm",
  lg: "size-16 text-xl",
};

/** A gym's logo, or its initials on its brand colour when it has none (or the image fails). */
export function GymMark({
  name,
  logoUrl,
  brandColor,
  size = "sm",
  className,
}: {
  name: string;
  logoUrl?: string | null;
  brandColor?: string | null;
  size?: Size;
  className?: string;
}) {
  const src = apiAsset(logoUrl);
  const [failed, setFailed] = useState<string | null>(null);

  if (src && failed !== src) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- redirecting, short-lived storage URL
      <img
        src={src}
        alt={`${name} logo`}
        onError={() => setFailed(src)}
        className={cn(
          "shrink-0 rounded-md bg-white object-contain p-0.5",
          BOX[size],
          className,
        )}
      />
    );
  }
  const color = validBrandColor(brandColor) ? brandColor : null;
  return (
    <span
      aria-hidden
      style={
        color
          ? {
              backgroundColor: color,
              color: luminance(color) >= 0.35 ? "#101312" : "#ffffff",
            }
          : undefined
      }
      className={cn(
        "flex shrink-0 items-center justify-center rounded-md font-display font-extrabold",
        !color && "bg-lime text-obsidian",
        BOX[size],
        className,
      )}
    >
      {initials(name)}
    </span>
  );
}

/** Gym brand lock-up for app shells: mark + gym name, with a quiet "on FitnessOS" note. */
export function GymBrand({
  gym,
  href = "/",
  compact = false,
  tone = "dark",
  poweredBy = false,
}: {
  gym: { name: string; logo_url?: string | null; brand_color?: string | null };
  href?: string;
  compact?: boolean;
  tone?: "dark" | "light";
  poweredBy?: boolean;
}) {
  return (
    <Link
      href={href}
      className="flex min-w-0 items-center gap-2.5"
      aria-label={`${gym.name} home`}
    >
      <GymMark
        name={gym.name}
        logoUrl={gym.logo_url}
        brandColor={gym.brand_color}
      />
      {!compact && (
        <span className="flex min-w-0 flex-col leading-tight">
          <span
            className={cn(
              "truncate font-display text-[15px] font-extrabold tracking-tight",
              tone === "dark" ? "text-cloud" : "text-obsidian",
            )}
          >
            {gym.name}
          </span>
          {poweredBy && (
            <span
              className={cn(
                "text-[10px] font-medium",
                tone === "dark" ? "text-cloud/45" : "text-obsidian/50",
              )}
            >
              on FitnessOS
            </span>
          )}
        </span>
      )}
    </Link>
  );
}
