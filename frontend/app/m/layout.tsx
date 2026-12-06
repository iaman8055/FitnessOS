import type { ReactNode } from "react";

import { MemberShell } from "@/components/layouts/member-shell";
import { AuthGate } from "@/features/auth/auth-gate";

export default function MemberLayout({ children }: { children: ReactNode }) {
  return (
    <AuthGate surface="member">
      <MemberShell>{children}</MemberShell>
    </AuthGate>
  );
}
