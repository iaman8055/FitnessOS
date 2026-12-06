import type { Metadata } from "next";

import { ExerciseLibrary } from "@/features/workouts/exercises-view";

export const metadata: Metadata = { title: "Exercise library · Gym" };

export default function Page() {
  return <ExerciseLibrary basePath="/gym/workouts" />;
}
