import type { Metadata } from "next";

import { StaffNotificationsView } from "@/features/notifications/staff-notifications-view";

export const metadata: Metadata = { title: "Notifications" };

export default function Page() {
  return <StaffNotificationsView />;
}
