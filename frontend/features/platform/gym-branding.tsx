"use client";

import { ImagePlus, Palette, Trash2 } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";

import { GymMark } from "@/components/layouts/gym-brand";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ApiError } from "@/lib/api/errors";
import { luminance, validBrandColor } from "@/lib/branding";
import { cn } from "@/lib/utils";

import {
  LOGO_TYPES,
  logoProblem,
  useRemoveGymLogo,
  useUpdateGym,
  useUploadGymLogo,
  type GymDetail,
} from "./api";

const SWATCHES = [
  "#c6f432",
  "#38bdf8",
  "#f472b6",
  "#fb923c",
  "#facc15",
  "#34d399",
  "#a78bfa",
  "#ef4444",
];

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.detail : "Something went wrong. Try again.";
}

/** How the gym's console and member app headers will look. */
export function BrandPreview({
  name,
  logoUrl,
  color,
}: {
  name: string;
  logoUrl: string | null;
  color: string | null;
}) {
  const accent =
    validBrandColor(color) && luminance(color) >= 0.35 ? color : "#c6f432";
  const label = name.trim() || "Your gym";
  return (
    <div
      className="overflow-hidden rounded-lg border border-border"
      aria-label="Branding preview"
    >
      <div className="flex items-center gap-2.5 bg-obsidian px-3 py-3">
        <GymMark name={label} logoUrl={logoUrl} brandColor={color} />
        <span className="flex min-w-0 flex-col leading-tight">
          <span className="truncate font-display text-[15px] font-extrabold tracking-tight text-cloud">
            {label}
          </span>
          <span className="text-[10px] font-medium text-cloud/45">
            on FitnessOS
          </span>
        </span>
      </div>
      <div className="space-y-1 bg-obsidian px-3 pb-3">
        <div
          className="h-8 rounded-md px-3 text-xs font-medium leading-8 text-obsidian"
          style={{ backgroundColor: accent }}
        >
          Dashboard
        </div>
        <div className="h-8 rounded-md px-3 text-xs font-medium leading-8 text-cloud/60">
          Members
        </div>
      </div>
    </div>
  );
}

/** Logo and colour controls. Controlled: the parent decides when to save. */
export function BrandingPicker({
  name,
  logoUrl,
  color,
  onPickLogo,
  onRemoveLogo,
  onColor,
  busy = false,
}: {
  name: string;
  logoUrl: string | null;
  color: string | null;
  onPickLogo: (file: File) => void;
  onRemoveLogo?: () => void;
  onColor: (hex: string | null) => void;
  busy?: boolean;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const colorId = useId();
  const [pickError, setPickError] = useState("");
  const tooDark = validBrandColor(color) && luminance(color) < 0.35;

  return (
    <div className="grid gap-5 sm:grid-cols-[1fr_220px]">
      <div className="space-y-5">
        <div className="space-y-2">
          <p className="text-sm font-medium">Logo</p>
          <div className="flex items-center gap-3">
            <GymMark
              name={name.trim() || "Gym"}
              logoUrl={logoUrl}
              brandColor={color}
              size="lg"
            />
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() => fileRef.current?.click()}
              >
                <ImagePlus aria-hidden /> {logoUrl ? "Replace" : "Upload logo"}
              </Button>
              {logoUrl && onRemoveLogo && (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={onRemoveLogo}
                >
                  <Trash2 aria-hidden /> Remove
                </Button>
              )}
            </div>
            <input
              ref={fileRef}
              type="file"
              accept={LOGO_TYPES.join(",")}
              className="sr-only"
              tabIndex={-1}
              aria-hidden
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (!file) return;
                const problem = logoProblem(file);
                setPickError(problem ?? "");
                if (!problem) onPickLogo(file);
              }}
            />
          </div>
          <p className="text-xs text-text-muted">
            PNG, JPEG or WebP, up to 2 MB. A square image works best.
          </p>
          {pickError && (
            <p className="text-xs font-medium text-danger">{pickError}</p>
          )}
        </div>

        <div className="space-y-2">
          <label htmlFor={colorId} className="text-sm font-medium">
            Brand colour
          </label>
          <div className="flex flex-wrap items-center gap-2">
            {SWATCHES.map((hex) => (
              <button
                key={hex}
                type="button"
                disabled={busy}
                onClick={() => onColor(hex)}
                aria-label={`Use ${hex}`}
                aria-pressed={color === hex}
                className={cn(
                  "size-7 rounded-full border border-black/10 transition-transform hover:scale-110",
                  color === hex && "ring-2 ring-obsidian ring-offset-2",
                )}
                style={{ backgroundColor: hex }}
              />
            ))}
            <span className="relative inline-flex size-7 items-center justify-center overflow-hidden rounded-full border border-border">
              <Palette aria-hidden className="size-4 text-text-muted" />
              <input
                id={colorId}
                type="color"
                disabled={busy}
                value={validBrandColor(color) ? color : "#c6f432"}
                onChange={(e) => onColor(e.target.value.toLowerCase())}
                className="absolute inset-0 cursor-pointer opacity-0"
                title="Custom colour"
              />
            </span>
            {color && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => onColor(null)}
              >
                Default
              </Button>
            )}
          </div>
          <p className="text-xs text-text-muted">
            {color ? (
              <span className="font-mono">{color}</span>
            ) : (
              "FitnessOS lime"
            )}
            {tooDark &&
              " · too dark for the accent, so it's used for the logo badge only"}
          </p>
        </div>
      </div>
      <BrandPreview name={name} logoUrl={logoUrl} color={color} />
    </div>
  );
}

/** Branding card on the platform gym page: changes save as they're made. */
export function GymBrandingCard({ gym }: { gym: GymDetail }) {
  const upload = useUploadGymLogo(gym.id);
  const remove = useRemoveGymLogo(gym.id);
  const update = useUpdateGym(gym.id);
  const busy = upload.isPending || remove.isPending;
  const failed = upload.error ?? remove.error ?? update.error;
  // The colour picker fires on every drag step: show it at once, save once it settles.
  const [draft, setDraft] = useState<{ hex: string | null } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const { mutate: save } = update;
  useEffect(() => () => clearTimeout(timer.current), []);
  const onColor = (hex: string | null) => {
    setDraft({ hex });
    clearTimeout(timer.current);
    timer.current = setTimeout(
      () => save({ brand_color: hex }, { onSettled: () => setDraft(null) }),
      500,
    );
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Branding</CardTitle>
        <CardDescription>
          The gym&apos;s logo, name and colour on its dashboard, trainer console
          and member app. The owner can change these too.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {failed && <Alert tone="danger">{errorText(failed)}</Alert>}
        <BrandingPicker
          name={gym.name}
          logoUrl={gym.logo_url ?? null}
          color={draft ? draft.hex : (gym.brand_color ?? null)}
          busy={busy}
          onPickLogo={(file) => upload.mutate(file)}
          onRemoveLogo={() => remove.mutate()}
          onColor={onColor}
        />
      </CardContent>
    </Card>
  );
}
