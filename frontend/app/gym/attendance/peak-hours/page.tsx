import type { Metadata } from "next";

import { PeakHoursView } from "@/features/analytics/peak-hours-view";

export const metadata: Metadata = { title: "Peak hours · Gym" };

export default function Page() {
  return <PeakHoursView />;
}
