import type { Metadata } from "next";

import { PlansList } from "@/features/billing/plans-list";

export const metadata: Metadata = { title: "SaaS plans · Platform Admin" };

export default function Page() {
  return <PlansList />;
}
