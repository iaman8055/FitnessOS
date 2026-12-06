import type { Metadata } from "next";

import { MyMember } from "@/features/trainers/workspace";

export const metadata: Metadata = { title: "Member · Trainer" };

export default async function Page({ params }: { params: Promise<{ memberId: string }> }) {
  return <MyMember memberId={(await params).memberId} />;
}
