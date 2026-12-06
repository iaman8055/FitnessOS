import type { Metadata } from "next";

import { MyProgressScreen } from "@/features/member-app/progress";

export const metadata: Metadata = { title: "Progress" };

export default function Page() {
  return <MyProgressScreen />;
}
