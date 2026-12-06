import type { Metadata } from "next";

import { TrainersList } from "@/features/trainers/trainers-view";

export const metadata: Metadata = { title: "Trainers · Gym" };

export default function Page() {
  return <TrainersList />;
}
