import type { Metadata } from "next";

import { MemberProfile } from "@/features/member-app/member-profile";

export const metadata: Metadata = { title: "Profile" };

export default function Page() {
  return <MemberProfile />;
}
