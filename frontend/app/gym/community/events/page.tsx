import type { Metadata } from "next";

import { EventsView } from "@/features/community/events-view";

export const metadata: Metadata = { title: "Events · Gym" };

export default function Page() {
  return <EventsView />;
}
