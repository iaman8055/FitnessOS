import type { Metadata } from "next";

import { StaffView } from "@/features/staff/staff-view";

export const metadata: Metadata = { title: "Staff & roles · Gym" };

export default function Page() {
  return <StaffView />;
}
