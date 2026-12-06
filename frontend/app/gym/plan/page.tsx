import type { Metadata } from "next";

import { MyPlanView } from "@/features/billing/my-plan-view";

export const metadata: Metadata = { title: "Plan & usage · Gym" };

export default function Page() {
  return <MyPlanView />;
}
