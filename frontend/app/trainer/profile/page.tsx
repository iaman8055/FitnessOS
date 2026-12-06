import type { Metadata } from "next";

import { MyTrainerProfile } from "@/features/trainers/workspace";

export const metadata: Metadata = { title: "Profile · Trainer" };

export default function Page() {
  return <MyTrainerProfile />;
}
