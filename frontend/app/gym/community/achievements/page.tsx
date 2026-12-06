import type { Metadata } from "next";

import { AchievementsView } from "@/features/community/achievements-view";

export const metadata: Metadata = { title: "Wall of Fame · Gym" };

export default function Page() {
  return <AchievementsView />;
}
