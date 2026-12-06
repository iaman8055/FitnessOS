import type { Metadata } from "next";

import { CompetitionsView } from "@/features/community/competitions-view";

export const metadata: Metadata = { title: "Competitions · Gym" };

export default function Page() {
  return <CompetitionsView />;
}
