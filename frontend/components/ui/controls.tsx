import { useId, type ComponentProps, type ReactNode } from "react";

import { Label } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const FIELD =
  "w-full rounded-md border border-border bg-surface px-3 text-base text-text transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50 aria-invalid:border-danger sm:text-sm";

export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(FIELD, "h-11 pr-8", className)} {...props} />;
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return <textarea className={cn(FIELD, "min-h-24 py-2", className)} {...props} />;
}

/** Labelled wrapper for any control (select/textarea/custom) with error + hint wiring. */
export function Field({
  label,
  error,
  hint,
  children,
}: {
  label: string;
  error?: string;
  hint?: ReactNode;
  children: (id: string, describedBy: string | undefined) => ReactNode;
}) {
  const id = useId();
  const describedBy = error ? `${id}-error` : hint ? `${id}-hint` : undefined;
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children(id, describedBy)}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-danger">
          {error}
        </p>
      ) : hint ? (
        <p id={`${id}-hint`} className="text-xs text-text-muted">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
