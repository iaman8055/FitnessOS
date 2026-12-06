import type { Metadata } from "next";

import { FoodsView } from "@/features/nutrition/foods-view";

export const metadata: Metadata = { title: "Food library · Gym" };

export default function Page() {
  return <FoodsView basePath="/gym/nutrition" />;
}
