import type { Metadata } from "next";

import { OfflineScreen } from "@/features/pwa/offline-screen";

export const metadata: Metadata = { title: "Offline" };

export default function Page() {
  return <OfflineScreen />;
}
