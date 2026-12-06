import type { Metadata } from "next";

import { FollowupsView } from "@/features/leads/pipeline-view";

export const metadata: Metadata = { title: "Follow-ups · Gym" };

export default function Page() {
  return <FollowupsView />;
}
