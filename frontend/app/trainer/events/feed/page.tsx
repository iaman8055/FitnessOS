import type { Metadata } from "next";

import { StaffFeedView } from "@/features/community/feed-view";

export const metadata: Metadata = { title: "Community · Trainer" };

export default function Page() {
  return <StaffFeedView surface="trainer" />;
}
