import type { Metadata } from "next";

import { NutritionDayScreen } from "@/features/member-app/nutrition-day";
import { TrainTabs } from "@/features/member-app/train-tabs";

export const metadata: Metadata = { title: "Meals" };

export default function Page() {
  return (
    <>
      <TrainTabs active="meals" />
      <NutritionDayScreen />
    </>
  );
}
