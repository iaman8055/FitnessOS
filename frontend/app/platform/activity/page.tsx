import type { Metadata } from "next";

import { ActivityView } from "@/features/platform/activity-view";

export const metadata: Metadata = { title: "Activity · Platform Admin" };

export default function Page() {
  return <ActivityView />;
}
