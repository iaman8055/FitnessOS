import type { Metadata } from "next";

import { MemberOnboarding } from "@/features/members/member-onboarding";

export const metadata: Metadata = { title: "Add member · Gym" };

export default function Page() {
  return <MemberOnboarding />;
}
