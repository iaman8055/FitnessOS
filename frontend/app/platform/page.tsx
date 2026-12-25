import type { Metadata } from "next";

import { PlatformOverview } from "@/features/platform/overview";

export const metadata: Metadata = { title: "Dashboard · Platform Admin" };

export default function Page() {
  return <PlatformOverview />;
}
