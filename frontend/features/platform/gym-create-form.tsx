"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import {
  ArrowLeft,
  Building2,
  CheckCircle2,
  Loader2,
  MailCheck,
  Palette,
  XCircle,
} from "lucide-react";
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

import { COUNTRIES, countryByCode, CURRENCIES, TIMEZONES } from "@/lib/regions";

import {
  cleanSlugInput,
  SLUG_PATTERN,
  uploadGymLogo,
  useCreateGym,
  useSlugCheck,
} from "./api";
import { BrandingPicker } from "./gym-branding";

export { TIMEZONES };

const slugify = (v: string) =>
  v
    .toLowerCase()
    .replace(/[^a-z0-9_]+/g, "-")
    .replace(/^[-_]+|[-_]+$/g, "")
    .slice(0, 63);

const required = (what: string) =>
  z.string().trim().min(1, `Enter the ${what}`);
// Same rule as the API: optional +country code, then 7-15 digits (spaces and dashes allowed).
const phone = (what: string) =>
  required(what).refine(
    (v) => /^\+?[0-9]{7,15}$/.test(v.replace(/[\s\-().]/g, "")),
    `Enter a valid ${what}`,
  );

const schema = z.object({
  name: z.string().trim().min(2, "Enter the gym's name").max(120),
  slug: z
    .string()
    .trim()
    .max(63)
    .refine(
      (v) => v === "" || (v.length >= 2 && SLUG_PATTERN.test(v)),
      "Use lowercase letters and numbers, with single - or _ between words",
    ),
  legal_name: z
    .string()
    .trim()
    .min(2, "Enter the registered legal name")
    .max(200),
  timezone: z.string(),
  country: z.string().regex(/^[A-Z]{2}$/, "Choose a country"),
  currency: z.string().regex(/^[A-Z]{3}$/, "Choose a currency"),
  contact_name: required("contact person's name").max(120),
  contact_email: z.email("Enter a valid contact email"),
  contact_phone: phone("contact phone number"),
  owner_name: required("owner's name").max(120),
  owner_email: z.email("Enter the owner's email"),
  owner_phone: phone("owner's phone number"),
  plan_id: z.string().min(1, "Choose a plan"),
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
    setValue,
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
      contact_name: "",
      contact_email: "",
      contact_phone: "",
      owner_name: "",
      owner_email: "",
      owner_phone: "",
      plan_id: "",
      price_id: "",
      start: "trial",
    },
  });
  const name = useWatch({ control, name: "name" });
  const slugInput = useWatch({ control, name: "slug" });
  const country = countryByCode(useWatch({ control, name: "country" }));
  const effectiveSlug = slugInput.trim() || slugify(name);
  const slugCheck = useSlugCheck(effectiveSlug);
  const slugTaken = slugCheck.available === false;
  const planId = useWatch({ control, name: "plan_id" });
  const plans = usePlans();
  const activePlans = plans.data?.filter((p) => p.status === "active") ?? [];
  const selectedPlan = activePlans.find((p) => p.id === planId);

  const onSubmit = handleSubmit((v) => {
    setFormError("");
    if (slugTaken) {
      setError("slug", {
        message:
          slugCheck.message ?? "This web address is taken. Choose another.",
      });
      return;
    }
    create.mutate(
      {
        name: v.name,
        slug: v.slug || null,
        legal_name: v.legal_name,
        timezone: v.timezone,
        country: v.country,
        currency: v.currency,
        contact_name: v.contact_name,
        contact_email: v.contact_email,
        contact_phone: v.contact_phone,
        owner: {
          full_name: v.owner_name,
          email: v.owner_email,
          phone: v.owner_phone,
        },
        plan_id: v.plan_id,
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
                "contact_name",
                "contact_email",
                "contact_phone",
                "plan_id",
              ],
              {
                "owner.email": "owner_email",
                "owner.full_name": "owner_name",
                "owner.phone": "owner_phone",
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
            label="Gym name *"
            error={errors.name?.message}
            {...register("name")}
          />
          <FormField
            label="Legal name *"
            placeholder="As registered (e.g. Iron Temple Fitness Pvt Ltd)"
            error={errors.legal_name?.message}
            {...register("legal_name")}
          />
          <div className="sm:col-span-2">
            <FormField
              label="Web address"
              placeholder={slugify(name) || "iron-temple"}
              autoComplete="off"
              spellCheck={false}
              error={
                errors.slug?.message ??
                (slugTaken ? slugCheck.message : undefined)
              }
              hint={
                <SlugStatus
                  slug={effectiveSlug}
                  checking={slugCheck.checking}
                  available={slugCheck.available}
                  blank={!slugInput.trim()}
                />
              }
              {...register("slug", {
                onChange: (e: React.ChangeEvent<HTMLInputElement>) => {
                  const cleaned = cleanSlugInput(e.target.value);
                  if (cleaned !== e.target.value)
                    setValue("slug", cleaned, { shouldValidate: true });
                },
              })}
            />
          </div>
          <Field label="Country *" error={errors.country?.message}>
            {(id, d) => (
              <Select
                id={id}
                aria-describedby={d}
                {...register("country", {
                  onChange: (e: React.ChangeEvent<HTMLSelectElement>) => {
                    const c = countryByCode(e.target.value);
                    if (!c) return;
                    setValue("currency", c.currency, { shouldValidate: true });
                    setValue("timezone", c.timezone);
                  },
                })}
              >
                {COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Currency *" error={errors.currency?.message}>
            {(id, d) => (
              <Select id={id} aria-describedby={d} {...register("currency")}>
                {CURRENCIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="Time zone" error={errors.timezone?.message}>
            {(id, d) => (
              <Select id={id} aria-describedby={d} {...register("timezone")}>
                {TIMEZONES.map((tz) => (
                  <option key={tz}>{tz}</option>
                ))}
              </Select>
            )}
          </Field>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Contact person</CardTitle>
          <CardDescription>
            Who FitnessOS contacts about this gym (billing, support).
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <FormField
            label="Contact name *"
            autoComplete="off"
            error={errors.contact_name?.message}
            {...register("contact_name")}
          />
          <FormField
            label="Contact email *"
            type="email"
            autoComplete="off"
            error={errors.contact_email?.message}
            {...register("contact_email")}
          />
          <FormField
            label="Contact phone *"
            type="tel"
            placeholder={`${country?.dial ?? "+91"} 98765 43210`}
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
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <FormField
            label="Owner name *"
            autoComplete="off"
            error={errors.owner_name?.message}
            {...register("owner_name")}
          />
          <FormField
            label="Owner email *"
            type="email"
            autoComplete="off"
            error={errors.owner_email?.message}
            {...register("owner_email")}
          />
          <FormField
            label="Owner phone *"
            type="tel"
            autoComplete="off"
            placeholder={`${country?.dial ?? "+91"} 98765 43210`}
            error={errors.owner_phone?.message}
            {...register("owner_phone")}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Plan</CardTitle>
          <CardDescription>
            The plan decides which features the gym gets.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <Field label="SaaS plan *" error={errors.plan_id?.message}>
            {(id, d) => (
              <Select id={id} aria-describedby={d} {...register("plan_id")}>
                <option value="">Choose a plan…</option>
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
        <Button type="submit" disabled={create.isPending || slugTaken}>
          {create.isPending ? "Registering…" : "Register gym and invite owner"}
        </Button>
      </div>
    </form>
  );
}

function SlugStatus({
  slug,
  checking,
  available,
  blank,
}: {
  slug: string;
  checking: boolean;
  available: boolean | undefined;
  blank: boolean;
}) {
  if (!slug) return <>Lowercase letters, numbers, - and _ only.</>;
  if (checking)
    return (
      <span className="inline-flex items-center gap-1">
        <Loader2 aria-hidden className="size-3 animate-spin" /> Checking “{slug}
        ”…
      </span>
    );
  if (available)
    return (
      <span className="inline-flex items-center gap-1 font-medium text-success">
        <CheckCircle2 aria-hidden className="size-3.5" /> “{slug}” is available
        {blank ? " (made from the gym name)" : ""}
      </span>
    );
  if (available === false)
    return (
      <span className="inline-flex items-center gap-1 font-medium text-danger">
        <XCircle aria-hidden className="size-3.5" /> “{slug}” is taken. Choose
        another.
      </span>
    );
  return <>Lowercase letters, numbers, - and _ only.</>;
}
