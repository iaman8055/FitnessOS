import type { components } from "@/lib/api/generated/schema";
import type { Surface } from "@/config/navigation";

export type Me = components["schemas"]["MeResponse"];

/** Where a signed-in user lands. UX only — the API enforces access on every request. */
export function homeFor(me: Me): string {
  if (me.scope === "platform") return "/platform";
  if (me.scope === "user" || !me.gym) return "/select-gym";
  switch (me.gym.kind) {
    case "owner":
    case "staff":
    case "support":
      return "/gym";
    case "trainer":
      return "/trainer";
    case "member":
      return "/m";
  }
}

export function canAccess(me: Me, surface: Surface): boolean {
  if (surface === "platform") return me.scope === "platform";
  if (me.scope !== "tenant" || !me.gym) return false;
  const kind = me.gym.kind;
  if (surface === "gym") return kind === "owner" || kind === "staff" || kind === "support";
  if (surface === "trainer") return kind === "trainer";
  return kind === "member";
}

/** Only same-site relative paths are honoured as post-login destinations (no open redirects). */
export function safeNext(next: string | null | undefined): string | null {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return null;
  return next;
}

export function surfaceOf(pathname: string): Surface | null {
  if (pathname === "/platform" || pathname.startsWith("/platform/")) return "platform";
  if (pathname === "/gym" || pathname.startsWith("/gym/")) return "gym";
  if (pathname === "/trainer" || pathname.startsWith("/trainer/")) return "trainer";
  if (pathname === "/m" || pathname.startsWith("/m/")) return "member";
  return null;
}
