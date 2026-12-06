import type { Metadata } from "next";

import { GymsList } from "@/features/platform/gyms-list";

export const metadata: Metadata = { title: "Gyms · Platform Admin" };

export default function Page() {
  return <GymsList />;
}
