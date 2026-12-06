import type { ReactNode } from "react";

import { ConsoleShell } from "@/components/layouts/console-shell";
import { AuthGate } from "@/features/auth/auth-gate";

export default function PlatformLayout({ children }: { children: ReactNode }) {
  return (
    <AuthGate surface="platform">
      <ConsoleShell surface="platform">{children}</ConsoleShell>
    </AuthGate>
  );
}
