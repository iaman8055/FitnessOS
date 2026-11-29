import {
  Activity,
  BarChart3,
  Building2,
  CalendarDays,
  CreditCard,
  Dumbbell,
  Fingerprint,
  Home,
  LayoutDashboard,
  Layers,
  MessageCircle,
  Salad,
  Settings,
  Trophy,
  User,
  Users,
  type LucideIcon,
} from "lucide-react";

/**
 * Navigation for each surface. `phase` is the roadmap phase that builds the section; the shell
 * renders an honest "not built yet" state until then (docs/DEVELOPMENT_ROADMAP.md).
 */
export type NavItem = {
  slug: string; // "" = surface home
  label: string;
  icon: LucideIcon;
  phase: number;
  description: string;
};

export type Surface = "platform" | "gym" | "trainer" | "member";

export type SurfaceConfig = {
  surface: Surface;
  title: string;
  basePath: string;
  items: NavItem[];
};

export const SURFACES: Record<Surface, SurfaceConfig> = {
  platform: {
    surface: "platform",
    title: "Platform Admin",
    basePath: "/platform",
    items: [
      { slug: "", label: "Overview", icon: LayoutDashboard, phase: 3, description: "Platform KPIs, gym growth and health." },
      { slug: "gyms", label: "Gyms", icon: Building2, phase: 3, description: "Register, manage, suspend and reactivate gyms." },
      { slug: "plans", label: "SaaS plans", icon: Layers, phase: 4, description: "Plans, pricing, feature entitlements and usage limits." },
      { slug: "billing", label: "Billing", icon: CreditCard, phase: 4, description: "Subscriptions, invoices and renewals." },
      { slug: "reports", label: "Reports", icon: BarChart3, phase: 16, description: "Growth, revenue, churn and feature usage." },
    ],
  },
  gym: {
    surface: "gym",
    title: "Gym",
    basePath: "/gym",
    items: [
      { slug: "", label: "Dashboard", icon: LayoutDashboard, phase: 5, description: "Members, revenue, attendance and activity at a glance." },
      { slug: "members", label: "Members", icon: Users, phase: 6, description: "Registration, memberships, renewals and payments." },
      { slug: "trainers", label: "Trainers", icon: Dumbbell, phase: 7, description: "Trainer profiles and member assignments." },
      { slug: "attendance", label: "Attendance", icon: Fingerprint, phase: 11, description: "Biometric devices, check-ins and peak hours." },
      { slug: "community", label: "Community", icon: Trophy, phase: 13, description: "Notices, events, competitions and Wall of Fame." },
      { slug: "leads", label: "Enquiries", icon: MessageCircle, phase: 14, description: "Lead pipeline, follow-ups and WhatsApp conversations." },
      { slug: "reports", label: "Reports", icon: BarChart3, phase: 16, description: "Membership, revenue, attendance and lead reports." },
      { slug: "settings", label: "Settings", icon: Settings, phase: 5, description: "Gym profile, branches, staff and roles." },
    ],
  },
  trainer: {
    surface: "trainer",
    title: "Trainer",
    basePath: "/trainer",
    items: [
      { slug: "", label: "Today", icon: LayoutDashboard, phase: 7, description: "Sessions, plan reviews and member progress." },
      { slug: "members", label: "My members", icon: Users, phase: 7, description: "Assigned members and their fitness history." },
      { slug: "workouts", label: "Workout plans", icon: Dumbbell, phase: 8, description: "Plan builder, exercise library and assignments." },
      { slug: "nutrition", label: "Nutrition", icon: Salad, phase: 9, description: "Nutrition plans, targets and approved alternatives." },
      { slug: "events", label: "Events", icon: CalendarDays, phase: 13, description: "Upcoming gym events and competitions." },
    ],
  },
  member: {
    surface: "member",
    title: "Member",
    basePath: "/m",
    items: [
      { slug: "", label: "Home", icon: Home, phase: 6, description: "Your membership, today's plan and gym updates." },
      { slug: "train", label: "Train", icon: Dumbbell, phase: 8, description: "Today's workout and your nutrition plan." },
      { slug: "progress", label: "Progress", icon: Activity, phase: 9, description: "Body metrics, targets and progress charts." },
      { slug: "community", label: "Community", icon: Trophy, phase: 13, description: "Announcements, events and achievements." },
      { slug: "profile", label: "Profile", icon: User, phase: 6, description: "Your details, membership and privacy settings." },
    ],
  },
};

export function hrefFor(config: SurfaceConfig, item: NavItem): string {
  return item.slug ? `${config.basePath}/${item.slug}` : config.basePath;
}

/** Resolve the nav item for a catch-all route segment list; undefined → 404. */
export function resolveSection(config: SurfaceConfig, segments: string[] | undefined): NavItem | undefined {
  const slug = segments?.join("/") ?? "";
  return config.items.find((item) => item.slug === slug);
}
