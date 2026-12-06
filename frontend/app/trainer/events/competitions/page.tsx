import type { Metadata } from "next";

import { CompetitionsView } from "@/features/community/competitions-view";

export const metadata: Metadata = { title: "Competitions · Trainer" };

export default function Page() {
  return <CompetitionsView surface="trainer" />;
}
