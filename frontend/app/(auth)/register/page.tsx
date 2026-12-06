"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { Rocket } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AuthCard } from "@/features/auth/auth-card";
import { newPassword, PASSWORD_HINT } from "@/features/auth/password-schema";
import { api, unwrap } from "@/lib/api/client";
import { applyApiError } from "@/lib/api/form-errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { homeFor } from "@/lib/auth/routing";

const schema = z.object({
  gym_name: z.string().trim().min(2, "Enter your gym's name").max(120),
  full_name: z.string().trim().min(1, "Enter your name").max(120),
  email: z.email("Enter a valid email"),
  phone: z.string().trim().max(20),
  password: newPassword,
});
type Values = z.infer<typeof schema>;

function useSignupConfig() {
  return useQuery({
    queryKey: ["auth", "signup-config"],
    queryFn: async () => unwrap(await api.GET("/api/v1/auth/signup-config")),
    staleTime: 5 * 60_000,
  });
}

export default function RegisterPage() {
  const config = useSignupConfig();
  const { adoptTokens } = useAuth();
  const router = useRouter();
  const [formError, setFormError] = useState("");
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { gym_name: "", full_name: "", email: "", phone: "", password: "" } });

  if (config.isPending) return <Skeleton className="h-96" />;
  if (!config.data?.enabled) {
    return (
      <AuthCard title="Get FitnessOS for your gym">
        <Alert tone="info">Online signup isn&apos;t open right now. Contact FitnessOS and we&apos;ll set up your gym.</Alert>
        <Link href="/login" className="text-sm font-medium text-accent-text hover:underline">
          Back to sign in
        </Link>
      </AuthCard>
    );
  }

  const onSubmit = handleSubmit(async (v) => {
    setFormError("");
    try {
      const tokens = unwrap(await api.POST("/api/v1/auth/register-gym", { body: { ...v, phone: v.phone || null } }));
      const me = await adoptTokens(tokens);
      router.replace(homeFor(me));
    } catch (error) {
      setFormError(applyApiError(error, setError, ["gym_name", "full_name", "email", "phone", "password"]));
    }
  });

  return (
    <AuthCard
      title="Start your free trial"
      description={`${config.data.trial_days}-day trial of the ${config.data.plan_name} plan. No card needed.`}
    >
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        {formError && <Alert tone="danger">{formError}</Alert>}
        <FormField label="Gym name" error={errors.gym_name?.message} {...register("gym_name")} />
        <FormField label="Your name" autoComplete="name" error={errors.full_name?.message} {...register("full_name")} />
        <FormField label="Email" type="email" autoComplete="email" error={errors.email?.message} {...register("email")} />
        <FormField label="Phone (optional)" type="tel" autoComplete="tel" error={errors.phone?.message} {...register("phone")} />
        <FormField
          label="Password"
          type="password"
          autoComplete="new-password"
          hint={PASSWORD_HINT}
          error={errors.password?.message}
          {...register("password")}
        />
        <Button type="submit" size="lg" className="w-full" disabled={isSubmitting}>
          <Rocket aria-hidden /> {isSubmitting ? "Setting up your gym…" : "Create my gym"}
        </Button>
        <p className="text-center text-sm text-text-muted">
          Already using FitnessOS?{" "}
          <Link href="/login" className="font-medium text-accent-text hover:underline">
            Sign in
          </Link>
        </p>
      </form>
    </AuthCard>
  );
}
