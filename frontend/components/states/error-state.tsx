"use client";

import { AlertTriangle, RotateCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";

type ErrorStateProps = {
  error: unknown;
  title?: string;
  onRetry?: () => void;
};

export function ErrorState({ error, title = "Something went wrong", onRetry }: ErrorStateProps) {
  const apiError = error instanceof ApiError ? error : null;
  const message = apiError?.isFeatureLocked
    ? `${apiError.detail} Ask the gym owner to upgrade the plan.`
    : (apiError?.detail ?? "We couldn't load this. Check your connection and try again.");

  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-lg border border-danger/30 bg-danger/5 p-5">
      <div className="flex items-center gap-2 text-danger">
        <AlertTriangle aria-hidden className="size-5" />
        <h2 className="font-semibold">{title}</h2>
      </div>
      <p className="text-sm text-text-muted">{message}</p>
      {apiError?.requestId && (
        <p className="text-xs text-text-muted">
          Request ID: <code className="select-all font-mono">{apiError.requestId}</code>
        </p>
      )}
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          <RotateCw aria-hidden /> Try again
        </Button>
      )}
    </div>
  );
}
