import type { Metadata } from "next";

import { TrainerToday } from "@/features/trainers/workspace";

export const metadata: Metadata = { title: "Today · Trainer" };

export default function Page() {
  return <TrainerToday />;
}
