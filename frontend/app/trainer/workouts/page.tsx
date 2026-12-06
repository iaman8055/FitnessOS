import type { Metadata } from "next";

import { WorkoutPlansList } from "@/features/workouts/plans-list";

export const metadata: Metadata = { title: "Workout plans · Trainer" };

export default function Page() {
  return <WorkoutPlansList basePath="/trainer/workouts" />;
}
