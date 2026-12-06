"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { KeyRound } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard, useHashToken } from "@/features/auth/auth-card";
import { newPassword, PASSWORD_HINT } from "@/features/auth/password-schema";
import { api, unwrapEmpty } from "@/lib/api/client";
import { applyApiError } from "@/lib/api/form-errors";

const schema = z
  .object({ password: newPassword, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords don't match" });
type Values = z.infer<typeof schema>;

export default function ResetPasswordPage() {
  const token = useHashToken();
  const [done, setDone] = useState(false);
  const [formError, setFormError] = useState("");
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { password: "", confirm: "" } });

  useEffect(() => {
    // Drop the secret from the address bar and history once read.
    if (token) window.history.replaceState(null, "", window.location.pathname);
  }, [token]);

  const onSubmit = handleSubmit(async (values) => {
    if (!token) return;
    setFormError("");
    try {
      unwrapEmpty(await api.POST("/api/v1/auth/password/reset", { body: { token, password: values.password } }));
      setDone(true);
    } catch (error) {
      setFormError(applyApiError(error, setError, ["password"]));
    }
  });

  if (token === undefined) return null;

  return (
    <AuthCard title="Choose a new password" description="This signs you out on every device.">
      {done ? (
        <div className="space-y-4">
          <Alert tone="success">Password updated. Sign in with your new password.</Alert>
          <Button asChild size="lg" className="w-full">
            <Link href="/login">Sign in</Link>
          </Button>
        </div>
      ) : !token ? (
        <div className="space-y-4">
          <Alert tone="danger">This reset link is incomplete. Open the link from your email again.</Alert>
          <Link href="/forgot-password" className="text-sm font-medium text-accent-text hover:underline">
            Request a new link
          </Link>
        </div>
      ) : (
        <form onSubmit={onSubmit} noValidate className="space-y-4">
          {formError && (
            <Alert tone="danger">
              {formError}{" "}
              <Link href="/forgot-password" className="font-medium underline">
                Request a new link
              </Link>
            </Alert>
          )}
          <FormField
            label="New password"
            type="password"
            autoComplete="new-password"
            hint={PASSWORD_HINT}
            error={errors.password?.message}
            {...register("password")}
          />
          <FormField
            label="Confirm password"
            type="password"
            autoComplete="new-password"
            error={errors.confirm?.message}
            {...register("confirm")}
          />
          <Button type="submit" size="lg" className="w-full" disabled={isSubmitting}>
            <KeyRound aria-hidden /> {isSubmitting ? "Saving…" : "Save password"}
          </Button>
        </form>
      )}
    </AuthCard>
  );
}
