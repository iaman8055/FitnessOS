import type { Metadata } from "next";

import { TrainerDetailView } from "@/features/trainers/trainers-view";

export const metadata: Metadata = { title: "Trainer · Gym" };

export default async function Page({ params }: { params: Promise<{ trainerId: string }> }) {
  return <TrainerDetailView trainerId={(await params).trainerId} />;
}
