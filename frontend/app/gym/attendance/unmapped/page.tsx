import type { Metadata } from "next";

import { UnmappedView } from "@/features/attendance/unmapped-view";

export const metadata: Metadata = { title: "Unknown device users · Gym" };

export default function Page() {
  return <UnmappedView />;
}
