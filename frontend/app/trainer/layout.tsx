import type { ReactNode } from "react";

import { ConsoleShell } from "@/components/layouts/console-shell";
import { AuthGate } from "@/features/auth/auth-gate";

export default function TrainerLayout({ children }: { children: ReactNode }) {
  return (
    <AuthGate surface="trainer">
      <ConsoleShell surface="trainer">{children}</ConsoleShell>
    </AuthGate>
  );
}
