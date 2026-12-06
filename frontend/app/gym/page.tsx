import type { Metadata } from "next";

import { GymDashboard } from "@/features/gym-dashboard/dashboard-view";

export const metadata: Metadata = { title: "Dashboard · Gym" };

export default function Page() {
  return <GymDashboard />;
}
