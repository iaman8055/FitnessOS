"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { UserCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { FormField } from "@/components/forms/form-field";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { AuthCard, useHashToken } from "@/features/auth/auth-card";
import { newPassword, PASSWORD_HINT } from "@/features/auth/password-schema";
import { api, unwrap } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import { applyApiError } from "@/lib/api/form-errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { homeFor } from "@/lib/auth/routing";

const KIND_LABEL: Record<string, string> = { owner: "co-owner", staff: "staff member", trainer: "trainer", member: "member" };

export default function InvitePage() {
  const token = useHashToken();

  const preview = useQuery({
    queryKey: ["invitation-preview", token],
    enabled: !!token,
    queryFn: async () => unwrap(await api.POST("/api/v1/auth/invitations/preview", { body: { token: token! } })),
    staleTime: Infinity,
  });

  if (token === undefined) return null;
  if (!token) {
    return (
      <AuthCard title="Invitation">
        <Alert tone="danger">This invitation link is incomplete. Open the link from your email again.</Alert>
      </AuthCard>
    );
  }
  if (preview.isPending) {
    return (
      <AuthCard title="Invitation">
        <div aria-busy="true" className="space-y-3">
          <Skeleton className="h-5 w-3/4" />
          <Skeleton className="h-11 w-full" />
          <Skeleton className="h-11 w-full" />
        </div>
      </AuthCard>
    );
  }
  if (preview.error) {
    const msg = preview.error instanceof ApiError ? preview.error.detail : "We couldn't open this invitation.";
    return (
      <AuthCard title="Invitation unavailable">
        <Alert tone="danger">{msg}</Alert>
        <Link href="/login" className="text-sm font-medium text-accent-text hover:underline">
          Go to sign in
        </Link>
      </AuthCard>
    );
  }
  return <AcceptForm token={token} invite={preview.data} />;
}

type Preview = { gym_name: string; email: string; full_name: string; kind: string; account_exists: boolean };

function AcceptForm({ token, invite }: { token: string; invite: Preview }) {
  const { adoptTokens } = useAuth();
  const router = useRouter();
  const [formError, setFormError] = useState("");
  const existing = invite.account_exists;

  const schema = z.object({
    full_name: existing ? z.string().optional() : z.string().trim().min(1, "Enter your name").max(120),
    password: existing ? z.string().min(1, "Enter your password") : newPassword,
  });
  type Values = z.infer<typeof schema>;
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { full_name: invite.full_name, password: "" } });

  const accept = useMutation({
    mutationFn: async (values: Values) =>
      unwrap(
        await api.POST("/api/v1/auth/invitations/accept", {
          body: { token, password: values.password, full_name: existing ? null : (values.full_name ?? null) },
        }),
      ),
    onSuccess: async (tokens) => {
      window.history.replaceState(null, "", window.location.pathname);
      const me = await adoptTokens(tokens);
      router.replace(homeFor(me));
    },
    onError: (error) => setFormError(applyApiError(error, setError, ["password", "full_name"])),
  });

  return (
    <AuthCard
      title={`Join ${invite.gym_name}`}
      description={
        <>
          You&apos;re invited as a {KIND_LABEL[invite.kind] ?? invite.kind}, for <strong className="text-text">{invite.email}</strong>.
        </>
      }
    >
      <form
        onSubmit={handleSubmit((v) => {
          setFormError("");
          accept.mutate(v);
        })}
        noValidate
        className="space-y-4"
      >
        {formError && <Alert tone="danger">{formError}</Alert>}
        {existing ? (
          <Alert tone="info">You already have a FitnessOS account. Enter its password to add this gym.</Alert>
        ) : (
          <FormField label="Your name" autoComplete="name" error={errors.full_name?.message} {...register("full_name")} />
        )}
        <FormField
          label={existing ? "Password" : "Create a password"}
          type="password"
          autoComplete={existing ? "current-password" : "new-password"}
          hint={existing ? undefined : PASSWORD_HINT}
          error={errors.password?.message}
          {...register("password")}
        />
        <Button type="submit" size="lg" className="w-full" disabled={accept.isPending}>
          <UserCheck aria-hidden /> {accept.isPending ? "Joining…" : "Accept invitation"}
        </Button>
      </form>
    </AuthCard>
  );
}
