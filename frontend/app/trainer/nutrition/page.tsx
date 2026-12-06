import type { Metadata } from "next";

import { NutritionPlansList } from "@/features/nutrition/plans-list";

export const metadata: Metadata = { title: "Nutrition · Trainer" };

export default function Page() {
  return <NutritionPlansList basePath="/trainer/nutrition" />;
}
