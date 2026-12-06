"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, Mail } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { AuthCard } from "@/features/auth/auth-card";
import { api, unwrap } from "@/lib/api/client";
import { applyApiError } from "@/lib/api/form-errors";

const schema = z.object({ identifier: z.string().trim().min(3, "Enter the email on your account") });
type Values = z.infer<typeof schema>;

export default function ForgotPasswordPage() {
  const [sent, setSent] = useState<string | null>(null);
  const [formError, setFormError] = useState("");
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { identifier: "" } });

  const onSubmit = handleSubmit(async (values) => {
    setFormError("");
    try {
      const res = unwrap(await api.POST("/api/v1/auth/password/forgot", { body: values }));
      setSent(res.detail);
    } catch (error) {
      setFormError(applyApiError(error, setError, ["identifier"]));
    }
  });

  return (
    <AuthCard title="Reset your password" description="We'll email you a link to choose a new password.">
      {sent ? (
        <div className="space-y-4">
          <Alert tone="success">{sent} The link expires in 30 minutes.</Alert>
          <p className="text-sm text-text-muted">
            No email? Check spam, or ask your gym to confirm the email on your account. Phone-only accounts are reset by
            the gym.
          </p>
        </div>
      ) : (
        <form onSubmit={onSubmit} noValidate className="space-y-4">
          {formError && <Alert tone="danger">{formError}</Alert>}
          <FormField
            label="Email"
            type="email"
            autoComplete="email"
            autoCapitalize="none"
            error={errors.identifier?.message}
            {...register("identifier")}
          />
          <Button type="submit" size="lg" className="w-full" disabled={isSubmitting}>
            <Mail aria-hidden /> {isSubmitting ? "Sending…" : "Send reset link"}
          </Button>
        </form>
      )}
      <Link href="/login" className="inline-flex items-center gap-1 text-sm font-medium text-accent-text hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Back to sign in
      </Link>
    </AuthCard>
  );
}
