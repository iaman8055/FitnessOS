import type { Metadata } from "next";

import { MyMembers } from "@/features/trainers/workspace";

export const metadata: Metadata = { title: "My members · Trainer" };

export default function Page() {
  return <MyMembers />;
}
