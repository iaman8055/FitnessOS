import type { Metadata } from "next";

import { MessagesView } from "@/features/notifications/messages-view";

export const metadata: Metadata = { title: "Messages · Gym" };

export default function Page() {
  return <MessagesView />;
}
