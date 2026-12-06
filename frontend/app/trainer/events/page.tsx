import type { Metadata } from "next";

import { EventsView } from "@/features/community/events-view";

export const metadata: Metadata = { title: "Events · Trainer" };

export default function Page() {
  return <EventsView surface="trainer" />;
}
