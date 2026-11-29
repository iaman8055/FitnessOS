import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

// Status mapping is shared across the product (docs/DESIGN_SYSTEM.md §6).
const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold",
  {
    variants: {
      tone: {
        success: "bg-success/12 text-success",
        info: "bg-info/12 text-info",
        warning: "bg-warning/12 text-warning",
        danger: "bg-danger/12 text-danger",
        neutral: "bg-surface-muted text-text-muted",
        accent: "bg-accent text-accent-foreground",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export function Badge({
  className,
  tone,
  ...props
}: ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
