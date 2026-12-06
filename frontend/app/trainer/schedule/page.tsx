import type { Metadata } from "next";

import { MySchedule } from "@/features/trainers/workspace";

export const metadata: Metadata = { title: "Schedule · Trainer" };

export default function Page() {
  return <MySchedule />;
}
