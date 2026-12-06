import type { Metadata } from "next";

import { NutritionPlanBuilder } from "@/features/nutrition/plan-builder";

export const metadata: Metadata = { title: "Nutrition plan" };

export default async function Page({ params }: { params: Promise<{ planId: string }> }) {
  return <NutritionPlanBuilder planId={(await params).planId} basePath="/trainer/nutrition" />;
}
