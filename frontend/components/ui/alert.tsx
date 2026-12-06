import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

const TONES = {
  danger: { icon: AlertTriangle, cls: "border-danger/30 bg-danger/8 text-danger" },
  success: { icon: CheckCircle2, cls: "border-success/30 bg-success/8 text-success" },
  info: { icon: Info, cls: "border-info/30 bg-info/8 text-info" },
} as const;

export function Alert({ tone = "info", children, className }: { tone?: keyof typeof TONES; children: ReactNode; className?: string }) {
  const { icon: Icon, cls } = TONES[tone];
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cn("flex gap-2 rounded-md border p-3 text-sm", cls, className)}>
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div className="text-text">{children}</div>
    </div>
  );
}
