import type { Metadata } from "next";

import { PlanBuilder } from "@/features/workouts/plan-builder";

export const metadata: Metadata = { title: "Workout plan" };

export default async function Page({ params }: { params: Promise<{ planId: string }> }) {
  return <PlanBuilder planId={(await params).planId} basePath="/trainer/workouts" />;
}
