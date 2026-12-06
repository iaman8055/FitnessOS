import type { Metadata } from "next";

import { TrainScreen } from "@/features/member-app/train";
import { TrainTabs } from "@/features/member-app/train-tabs";

export const metadata: Metadata = { title: "Train" };

export default function Page() {
  return (
    <>
      <TrainTabs active="workout" />
      <TrainScreen />
    </>
  );
}
