import type { Metadata } from "next";

import { GymDetailView } from "@/features/platform/gym-detail";

export const metadata: Metadata = { title: "Gym · Platform Admin" };

export default async function Page({ params }: { params: Promise<{ gymId: string }> }) {
  return <GymDetailView gymId={(await params).gymId} />;
}
