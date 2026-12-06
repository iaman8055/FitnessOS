import type { Metadata } from "next";

import { StaffFeedView } from "@/features/community/feed-view";

export const metadata: Metadata = { title: "Community · Gym" };

export default function Page() {
  return <StaffFeedView />;
}
