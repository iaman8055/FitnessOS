import type { ReactNode } from "react";

import { ConsoleShell } from "@/components/layouts/console-shell";

export default function TrainerLayout({ children }: { children: ReactNode }) {
  return <ConsoleShell surface="trainer">{children}</ConsoleShell>;
}
