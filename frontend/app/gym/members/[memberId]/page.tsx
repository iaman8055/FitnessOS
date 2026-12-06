import type { Metadata } from "next";

import { MemberDetailView } from "@/features/members/member-detail";

export const metadata: Metadata = { title: "Member · Gym" };

export default async function Page({ params }: { params: Promise<{ memberId: string }> }) {
  return <MemberDetailView memberId={(await params).memberId} />;
}
