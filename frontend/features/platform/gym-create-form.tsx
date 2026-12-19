"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, Building2, MailCheck, Palette } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { PageHeader } from "@/components/data/data";
import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Field, Select } from "@/components/ui/controls";
import { applyApiError } from "@/lib/api/form-errors";

import { usePlans } from "@/features/billing/api";
import { formatMoney, INTERVAL_LABEL } from "@/lib/money";

import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";

import { uploadGymLogo, useCreateGym } from "./api";
import { BrandingPicker } from "./gym-branding";

export const TIMEZONES = [
  "Asia/Kolkata",
  "Asia/Dubai",
  "Asia/Singapore",
  "Europe/London",
  "America/New_York",
  "UTC",
];

const slugify = (v: string) =>
  v
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 63);

const schema = z.object({
  name: z.string().trim().min(2, "Enter the gym's name").max(120),
  slug: z
    .string()
    .trim()
    .regex(
      /^([a-z0-9]+(-[a-z0-9]+)*)?$/,
      "Lowercase letters, numbers and single hyphens",
    )
    .max(63),
  legal_name: z.string().trim().max(200),
  timezone: z.string(),
  country: z.string().regex(/^[A-Z]{2}$/, "Two-letter country code"),
  currency: z.string().regex(/^[A-Z]{3}$/, "Three-letter currency code"),
  contact_email: z.union([z.literal(""), z.email("Enter a valid email")]),
  contact_phone: z.string().trim().max(20),
  owner_name: z.string().trim().min(1, "Enter the owner's name").max(120),
  owner_email: z.email("Enter the owner's email"),
  plan_id: z.string(),
  price_id: z.string(),
  start: z.enum(["trial", "now"]),
});
type Values = z.infer<typeof schema>;

export function GymCreateForm() {
  const create = useCreateGym();
  const [formError, setFormError] = useState("");
  const [logo, setLogo] = useState<{ file: File; preview: string } | null>(
    null,
  );
  const logoFile = logo?.file ?? null;
  const pickLogo = (file: File | null) => {
    if (logo) URL.revokeObjectURL(logo.preview);
    setLogo(file ? { file, preview: URL.createObjectURL(file) } : null);
  };
  const [brandColor, setBrandColor] = useState<string | null>(null);
  const [branding, setBranding] = useState<
    { state: "idle" | "saving" | "done" } | { state: "failed"; message: string }
  >({
    state: "idle",
  });

  /** Branding is applied once the gym exists; a failure here doesn't undo the registration. */
  const applyBranding = async (gymId: string) => {
    if (!logoFile && !brandColor) return;
    setBranding({ state: "saving" });
    try {
      if (brandColor) {
        unwrap(
          await api.PATCH("/api/v1/platform/gyms/{gym_id}", {
            params: { path: { gym_id: gymId } },
            body: { brand_color: brandColor },
          }),
        );
      }
      if (logoFile) await uploadGymLogo(gymId, logoFile);
      setBranding({ state: "done" });
    } catch (e) {
      setBranding({
        state: "failed",
        message:
          e instanceof ApiError ? e.detail : "Couldn't save the branding.",
      });
    }
  };
  const {
    register,
    handleSubmit,
    setError,
    control,
    formState: { errors },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: "",
      slug: "",
      legal_name: "",
      timezone: "Asia/Kolkata",
      country: "IN",
      currency: "INR",
      contact_email: "",
      contact_phone: "",
      owner_name: "",
      owner_email: "",
      plan_id: "",
      price_id: "",
      start: "trial",
    },
  });
  const name = useWatch({ control, name: "name" });
  const planId = useWatch({ control, name: "plan_id" });
  const plans = usePlans();
  const activePlans = plans.data?.filter((p) => p.status === "active") ?? [];
  const selectedPlan = activePlans.find((p) => p.id === planId);

  const onSubmit = handleSubmit((v) => {
    setFormError("");
    create.mutate(
      {
        name: v.name,
        slug: v.slug || null,
        legal_name: v.legal_name || null,
        timezone: v.timezone,
        country: v.country,
        currency: v.currency,
        contact_email: v.contact_email || null,
        contact_phone: v.contact_phone || null,
        owner: { full_name: v.owner_name, email: v.owner_email },
        plan_id: v.plan_id || null,
        price_id: v.price_id || null,
        start_trial: v.start === "trial",
      },
      {
        onSuccess: (data) => void applyBranding(data.gym.id),
        onError: (error) =>
          setFormError(
            applyApiError(
              error,
              setError,
              [
                "name",
                "slug",
                "legal_name",
                "timezone",
                "country",
                "currency",
                "contact_email",
                "contact_phone",
              ],
              {
                "owner.email": "owner_email",
                "owner.full_name": "owner_name",
              },
            ),
          ),
      },
    );
  });

  if (create.data) {
    const { gym, owner_invitation } = create.data;
    return (
      <div className="mx-auto max-w-xl space-y-5">
        <Alert tone="success">
          <strong>{gym.name}</strong> is registered with a Main branch and its
          default roles.
        </Alert>
        {branding.state === "saving" && (
          <Alert tone="info">Applying the logo and brand colour…</Alert>
        )}
        {branding.state === "failed" && (
          <Alert tone="danger">
            The gym was created, but its branding wasn&apos;t saved:{" "}
            {branding.message} Set it from the gym&apos;s page.
          </Alert>
        )}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <MailCheck aria-hidden className="size-5 text-accent-text" />{" "}
              Owner invitation sent
            </CardTitle>
            <CardDescription>
              {owner_invitation.full_name} ({owner_invitation.email}) gets an
              email to set a password. The link expires in 7 days.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button asChild>
              <Link href={`/platform/gyms/${gym.id}`}>Open gym</Link>
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                create.reset();
                pickLogo(null);
                setBrandColor(null);
                setBranding({ state: "idle" });
              }}
            >
              Register another
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <form
      onSubmit={onSubmit}
      noValidate
      className="mx-auto max-w-3xl space-y-5"
    >
      <Link
        href="/platform/gyms"
        className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline"
      >
        <ArrowLeft aria-hidden className="size-4" /> Gyms
      </Link>
      <PageHeader
        title="Register a gym"
        description="Creates the gym, its Main branch and default roles, and invites the owner by email."
      />
      {formError && <Alert tone="danger">{formError}</Alert>}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Building2 aria-hidden className="size-5" /> Gym
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <FormField
            label="Gym name"
            error={errors.name?.message}
            {...register("name")}
          />
          <FormField
            label="Web address"
            placeholder={slugify(name) || "iron-temple"}
            hint={`Leave blank to use “${slugify(name) || "…"}”`}
            error={errors.slug?.message}
            {...register("slug")}
          />
          <FormField
            label="Legal name (optional)"
            error={errors.legal_name?.message}
            {...register("legal_name")}
          />
          <Field label="Time zone" error={errors.timezone?.message}>
            {(id, d) => (
              <Select id={id} aria-describedby={d} {...register("timezone")}>
                {TIMEZONES.map((tz) => (
                  <option key={tz}>{tz}</option>
                ))}
              </Select>
            )}
          </Field>
          <FormField
            label="Country"
            maxLength={2}
            error={errors.country?.message}
            {...register("country")}
          />
          <FormField
            label="Currency"
            maxLength={3}
            error={errors.currency?.message}
            {...register("currency")}
          />
          <FormField
            label="Contact email (optional)"
            type="email"
            error={errors.contact_email?.message}
            {...register("contact_email")}
          />
          <FormField
            label="Contact phone (optional)"
            type="tel"
            error={errors.contact_phone?.message}
            {...register("contact_phone")}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Palette aria-hidden className="size-5" /> Branding
          </CardTitle>
          <CardDescription>
            Optional. The gym&apos;s dashboard, trainer console and member app
            show its own logo, name and colour.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <BrandingPicker
            name={name}
            logoUrl={logo?.preview ?? null}
            color={brandColor}
            onPickLogo={pickLogo}
            onRemoveLogo={() => pickLogo(null)}
            onColor={setBrandColor}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Owner</CardTitle>
          <CardDescription>
            They receive an invitation and choose their own password. You never
            set it.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <FormField
            label="Owner name"
            autoComplete="off"
            error={errors.owner_name?.message}
            {...register("owner_name")}
          />
          <FormField
            label="Owner email"
            type="email"
            autoComplete="off"
            error={errors.owner_email?.message}
            {...register("owner_email")}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Plan</CardTitle>
          <CardDescription>
            Optional. Without a plan the gym has no features until one is
            assigned.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <Field label="SaaS plan">
            {(id) => (
              <Select id={id} {...register("plan_id")}>
                <option value="">No plan yet</option>
                {activePlans.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Price">
            {(id) => (
              <Select
                id={id}
                disabled={!selectedPlan}
                {...register("price_id")}
              >
                <option value="">No price (trial only)</option>
                {selectedPlan?.prices
                  .filter((x) => x.active)
                  .map((x) => (
                    <option key={x.id} value={x.id}>
                      {formatMoney(x.amount_minor, x.currency)}{" "}
                      {INTERVAL_LABEL[x.billing_interval]}
                    </option>
                  ))}
              </Select>
            )}
          </Field>
          <Field label="Start">
            {(id) => (
              <Select id={id} disabled={!selectedPlan} {...register("start")}>
                <option value="trial">
                  Free trial
                  {selectedPlan ? ` (${selectedPlan.trial_days} days)` : ""}
                </option>
                <option value="now">Bill now</option>
              </Select>
            )}
          </Field>
        </CardContent>
      </Card>

      <div className="flex justify-end gap-2">
        <Button variant="secondary" asChild>
          <Link href="/platform/gyms">Cancel</Link>
        </Button>
        <Button type="submit" disabled={create.isPending}>
          {create.isPending ? "Registering…" : "Register gym and invite owner"}
        </Button>
      </div>
    </form>
  );
}
