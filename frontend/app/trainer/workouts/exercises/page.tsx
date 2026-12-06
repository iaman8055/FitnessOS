import type { Metadata } from "next";

import { ExerciseLibrary } from "@/features/workouts/exercises-view";

export const metadata: Metadata = { title: "Exercise library · Trainer" };

export default function Page() {
  return <ExerciseLibrary basePath="/trainer/workouts" />;
}
