import type { Metadata } from "next";

import { AttendanceView } from "@/features/attendance/attendance-view";

export const metadata: Metadata = { title: "Attendance · Gym" };

export default function Page() {
  return <AttendanceView />;
}
