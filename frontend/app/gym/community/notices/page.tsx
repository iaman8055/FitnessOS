import type { Metadata } from "next";

import { NoticesView } from "@/features/community/notices-view";

export const metadata: Metadata = { title: "Notices · Gym" };

export default function Page() {
  return <NoticesView />;
}
