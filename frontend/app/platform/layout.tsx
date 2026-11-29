import type { ReactNode } from "react";

import { ConsoleShell } from "@/components/layouts/console-shell";

export default function PlatformLayout({ children }: { children: ReactNode }) {
  return <ConsoleShell surface="platform">{children}</ConsoleShell>;
}
