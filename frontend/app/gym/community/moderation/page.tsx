import type { Metadata } from "next";

import { ModerationView } from "@/features/community/achievements-view";

export const metadata: Metadata = { title: "Moderation · Gym" };

export default function Page() {
  return <ModerationView />;
}
