import type { Metadata } from "next";

import { GymSettingsView } from "@/features/gym-settings/settings-view";

export const metadata: Metadata = { title: "Settings · Gym" };

export default function Page() {
  return <GymSettingsView />;
}
