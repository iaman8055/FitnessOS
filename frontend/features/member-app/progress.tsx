"use client";

import { ProgressPanel } from "@/features/nutrition/progress-panel";

export function MyProgressScreen() {
  return (
    <div className="space-y-4 pb-24 pt-2">
      <div>
        <h1 className="font-display text-2xl font-extrabold">Progress</h1>
        <p className="text-sm text-text-muted">Your measurements, BMI and daily targets. Only you, your trainers and gym staff can see them.</p>
      </div>
      <ProgressPanel canRecord canSetTargets={false} canCalculate compact />
    </div>
  );
}
