import type { Metadata } from "next";

import { PlanEditor } from "@/features/billing/plan-editor";

export const metadata: Metadata = { title: "Plan · Platform Admin" };

export default async function Page({ params }: { params: Promise<{ planId: string }> }) {
  return <PlanEditor planId={(await params).planId} />;
}
