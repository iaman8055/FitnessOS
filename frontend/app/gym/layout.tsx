import type { ReactNode } from "react";

import { ConsoleShell } from "@/components/layouts/console-shell";
import { AuthGate } from "@/features/auth/auth-gate";

export default function GymLayout({ children }: { children: ReactNode }) {
  return (
    <AuthGate surface="gym">
      <ConsoleShell surface="gym">{children}</ConsoleShell>
    </AuthGate>
  );
}
