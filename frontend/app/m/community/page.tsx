import type { Metadata } from "next";

import { MemberCommunity } from "@/features/community/member-community";

export const metadata: Metadata = { title: "Community" };

export default function Page() {
  return <MemberCommunity />;
}
