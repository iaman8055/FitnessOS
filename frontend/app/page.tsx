import { ArrowRight, Building2, Dumbbell, LayoutDashboard, Smartphone } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/layouts/logo";

const SURFACES = [
  { href: "/platform", title: "Platform Admin", body: "Gyms, SaaS plans, billing and platform health.", icon: LayoutDashboard },
  { href: "/gym", title: "Gym", body: "Members, memberships, attendance, community and enquiries.", icon: Building2 },
  { href: "/trainer", title: "Trainer", body: "Assigned members, workout and nutrition plans.", icon: Dumbbell },
  { href: "/m", title: "Member app", body: "Mobile-first workouts, nutrition and progress.", icon: Smartphone },
];

/** Development entry hub. Replaced by sign-in + role-based redirect in Phase 2. */
export default function HomePage() {
  return (
    <div className="min-h-dvh bg-obsidian text-cloud">
      <div className="mx-auto flex max-w-5xl flex-col gap-10 px-4 py-12 lg:py-20">
        <Logo />
        <div className="max-w-2xl space-y-3">
          <h1 className="font-display text-4xl font-extrabold leading-10 tracking-tight">
            Run the gym. <span className="text-lime">Coach the members.</span>
          </h1>
          <p className="text-base text-cloud/70">
            Application shell for Phase 1. Sign-in and role-based access arrive in Phase 2. Until then each area shows
            what it will contain and when it gets built.
          </p>
        </div>
        <ul className="grid gap-3 sm:grid-cols-2">
          {SURFACES.map(({ href, title, body, icon: Icon }) => (
            <li key={href}>
              <Link
                href={href}
                className="group flex h-full items-start gap-4 rounded-lg border border-graphite-2 bg-graphite p-5 transition-colors hover:border-lime/50"
              >
                <Icon aria-hidden className="mt-0.5 size-5 text-lime" />
                <div className="flex-1 space-y-1">
                  <p className="font-semibold">{title}</p>
                  <p className="text-sm text-cloud/65">{body}</p>
                </div>
                <ArrowRight aria-hidden className="size-4 text-cloud/40 transition-transform group-hover:translate-x-0.5 group-hover:text-lime" />
              </Link>
            </li>
          ))}
        </ul>
        <Link href="/status" className="text-sm font-medium text-lime hover:underline">
          View system status →
        </Link>
      </div>
    </div>
  );
}
