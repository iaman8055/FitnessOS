import type { Metadata } from "next";

import { WorkoutPlansList } from "@/features/workouts/plans-list";

export const metadata: Metadata = { title: "Workouts · Gym" };

export default function Page() {
  return <WorkoutPlansList basePath="/gym/workouts" />;
}
