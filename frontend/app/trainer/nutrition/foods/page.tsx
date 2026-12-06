import type { Metadata } from "next";

import { FoodsView } from "@/features/nutrition/foods-view";

export const metadata: Metadata = { title: "Food library · Trainer" };

export default function Page() {
  return <FoodsView basePath="/trainer/nutrition" />;
}
