import type { Metadata } from "next";

import { MembershipPlansView } from "@/features/members/plans-view";

export const metadata: Metadata = { title: "Membership plans · Gym" };

export default function Page() {
  return <MembershipPlansView />;
}
