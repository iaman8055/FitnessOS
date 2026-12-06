import type { Metadata } from "next";

import { DevicesView } from "@/features/attendance/devices-view";

export const metadata: Metadata = { title: "Devices · Gym" };

export default function Page() {
  return <DevicesView />;
}
