"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { Eye, EyeOff, LogIn } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { api, unwrap } from "@/lib/api/client";
import { applyApiError } from "@/lib/api/form-errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { homeFor, safeNext } from "@/lib/auth/routing";

const schema = z.object({
  identifier: z.string().trim().min(3, "Enter your email or phone number"),
  password: z.string().min(1, "Enter your password"),
});
type Values = z.infer<typeof schema>;

export function LoginForm() {
  const { login, status, me } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [formError, setFormError] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const signup = useQuery({
    queryKey: ["auth", "signup-config"],
    queryFn: async () => unwrap(await api.GET("/api/v1/auth/signup-config")),
    staleTime: 5 * 60_000,
  });
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { identifier: "", password: "" } });

  // Already signed in (e.g. opened /login in a new tab): go straight to the app.
  useEffect(() => {
    if (status === "authenticated" && me) router.replace(next ?? homeFor(me));
  }, [status, me, next, router]);

  const onSubmit = handleSubmit(async (values) => {
    setFormError("");
    try {
      const profile = await login(values.identifier, values.password);
      // `next` only applies when it's reachable for this role; the gate redirects otherwise.
      router.replace(profile.scope === "user" ? "/select-gym" : (next ?? homeFor(profile)));
    } catch (error) {
      setFormError(applyApiError(error, setError, ["identifier", "password"]));
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      {formError && <Alert tone="danger">{formError}</Alert>}
      <FormField
        label="Email or phone"
        autoComplete="username"
        inputMode="email"
        autoCapitalize="none"
        spellCheck={false}
        placeholder="you@example.com or 98765 43210"
        error={errors.identifier?.message}
        {...register("identifier")}
      />
      <FormField
        label="Password"
        type={showPassword ? "text" : "password"}
        autoComplete="current-password"
        error={errors.password?.message}
        trailing={
          <Link href="/forgot-password" className="text-sm font-medium text-accent-text hover:underline">
            Forgot password?
          </Link>
        }
        {...register("password")}
      />
      <button
        type="button"
        onClick={() => setShowPassword((v) => !v)}
        className="flex items-center gap-1.5 text-xs text-text-muted hover:text-text"
        aria-pressed={showPassword}
      >
        {showPassword ? <EyeOff aria-hidden className="size-3.5" /> : <Eye aria-hidden className="size-3.5" />}
        {showPassword ? "Hide password" : "Show password"}
      </button>
      <Button type="submit" size="lg" className="w-full" disabled={isSubmitting}>
        <LogIn aria-hidden /> {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
      <p className="text-center text-xs text-text-muted">
        Members and staff get their account from their gym. Ask the front desk for an invitation.
      </p>
      {signup.data?.enabled && (
        <p className="text-center text-sm text-text-muted">
          Own a gym?{" "}
          <Link href="/register" className="font-medium text-accent-text hover:underline">
            Start a free trial
          </Link>
        </p>
      )}
    </form>
  );
}
