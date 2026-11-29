import type { ReactNode } from "react";

import { ConsoleShell } from "@/components/layouts/console-shell";

export default function GymLayout({ children }: { children: ReactNode }) {
  return <ConsoleShell surface="gym">{children}</ConsoleShell>;
}
