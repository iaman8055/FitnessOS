import {
  Activity,
  BarChart3,
  Building2,
  CalendarDays,
  ClipboardList,
  CreditCard,
  Dumbbell,
  Fingerprint,
  Gauge,
  History,
  Home,
  LayoutDashboard,
  Mail,
  Layers,
  MessageCircle,
  Salad,
  Settings,
  Tag,
  Trophy,
  User,
  UserCog,
  Users,
  Wallet,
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
  /** Has a real page; excluded from the "not built yet" placeholder routes. */
  built?: boolean;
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
      {
        slug: "",
        label: "Dashboard",
        icon: LayoutDashboard,
        phase: 3,
        description: "Platform KPIs, gym growth and health.",
        built: true,
      },
      {
        slug: "gyms",
        label: "Gyms",
        icon: Building2,
        phase: 3,
        description: "Register, manage, suspend and reactivate gyms.",
        built: true,
      },
      {
        slug: "activity",
        label: "Activity",
        icon: History,
        phase: 3,
        description: "Platform audit trail.",
        built: true,
      },
      {
        slug: "plans",
        label: "SaaS plans",
        icon: Layers,
        phase: 4,
        description: "Plans, pricing, feature entitlements and usage limits.",
        built: true,
      },
      {
        slug: "billing",
        label: "Billing",
        icon: CreditCard,
        phase: 4,
        description: "Subscriptions, invoices and renewals.",
        built: true,
      },
      {
        slug: "reports",
        label: "Reports",
        icon: BarChart3,
        phase: 16,
        description: "Gyms, growth and billing reports with exports.",
        built: true,
      },
    ],
  },
  gym: {
    surface: "gym",
    title: "Gym",
    basePath: "/gym",
    items: [
      {
        slug: "",
        label: "Dashboard",
        icon: LayoutDashboard,
        phase: 5,
        description: "Members, revenue, attendance and activity at a glance.",
        built: true,
      },
      {
        slug: "members",
        label: "Members",
        icon: Users,
        phase: 6,
        description: "Registration, memberships, renewals and payments.",
        built: true,
      },
      {
        slug: "membership-plans",
        label: "Plans",
        icon: Tag,
        phase: 6,
        description: "Membership plans, prices and reminders.",
        built: true,
      },
      {
        slug: "payments",
        label: "Payments",
        icon: Wallet,
        phase: 6,
        description: "Collections, receipts and sales reports.",
        built: true,
      },
      {
        slug: "workouts",
        label: "Workouts",
        icon: ClipboardList,
        phase: 8,
        description: "Workout plans and the exercise library.",
        built: true,
      },
      {
        slug: "nutrition",
        label: "Nutrition",
        icon: Salad,
        phase: 9,
        description: "Meal plans, approved alternatives and the food library.",
        built: true,
      },
      {
        slug: "trainers",
        label: "Trainers",
        icon: Dumbbell,
        phase: 7,
        description: "Trainer profiles and member assignments.",
        built: true,
      },
      {
        slug: "attendance",
        label: "Attendance",
        icon: Fingerprint,
        phase: 11,
        description: "Biometric devices, check-ins and peak hours.",
        built: true,
      },
      {
        slug: "community",
        label: "Community",
        icon: Trophy,
        phase: 13,
        description: "Notices, events, competitions and Wall of Fame.",
        built: true,
      },
      {
        slug: "leads",
        label: "Enquiries",
        icon: MessageCircle,
        phase: 14,
        description: "Lead pipeline, follow-ups and WhatsApp conversations.",
        built: true,
      },
      {
        slug: "messages",
        label: "Messages",
        icon: Mail,
        phase: 15,
        description: "Notification templates, channels and the delivery log.",
        built: true,
      },
      {
        slug: "reports",
        label: "Reports",
        icon: BarChart3,
        phase: 16,
        description: "Membership, revenue, attendance and lead reports.",
        built: true,
      },
      {
        slug: "staff",
        label: "Staff & roles",
        icon: UserCog,
        phase: 5,
        description: "Staff, trainers, invitations and roles.",
        built: true,
      },
      {
        slug: "plan",
        label: "Plan & usage",
        icon: Gauge,
        phase: 4,
        description: "Your FitnessOS plan, limits and invoices.",
        built: true,
      },
      {
        slug: "settings",
        label: "Settings",
        icon: Settings,
        phase: 3,
        description: "Gym profile, logo, branches and preferences.",
        built: true,
      },
    ],
  },
  trainer: {
    surface: "trainer",
    title: "Trainer",
    basePath: "/trainer",
    items: [
      {
        slug: "",
        label: "Today",
        icon: LayoutDashboard,
        phase: 7,
        description: "Sessions, plan reviews and member progress.",
        built: true,
      },
      {
        slug: "members",
        label: "My members",
        icon: Users,
        phase: 7,
        description: "Assigned members and their fitness history.",
        built: true,
      },
      {
        slug: "schedule",
        label: "Schedule",
        icon: CalendarDays,
        phase: 7,
        description: "Your personal training sessions.",
        built: true,
      },
      {
        slug: "workouts",
        label: "Workout plans",
        icon: Dumbbell,
        phase: 8,
        description: "Plan builder, exercise library and assignments.",
        built: true,
      },
      {
        slug: "nutrition",
        label: "Nutrition",
        icon: Salad,
        phase: 9,
        description: "Nutrition plans, targets and approved alternatives.",
        built: true,
      },
      {
        slug: "events",
        label: "Events",
        icon: CalendarDays,
        phase: 13,
        description: "Upcoming gym events and competitions.",
        built: true,
      },
      {
        slug: "profile",
        label: "Profile",
        icon: User,
        phase: 7,
        description: "Your trainer profile.",
        built: true,
      },
    ],
  },
  member: {
    surface: "member",
    title: "Member",
    basePath: "/m",
    items: [
      {
        slug: "",
        label: "Home",
        icon: Home,
        phase: 6,
        description: "Your membership, today's plan and gym updates.",
        built: true,
      },
      {
        slug: "train",
        label: "Train",
        icon: Dumbbell,
        phase: 8,
        description: "Today's workout and your nutrition plan.",
        built: true,
      },
      {
        slug: "progress",
        label: "Progress",
        icon: Activity,
        phase: 9,
        description: "Body metrics, targets and progress charts.",
        built: true,
      },
      {
        slug: "community",
        label: "Community",
        icon: Trophy,
        phase: 13,
        description: "Announcements, events and achievements.",
        built: true,
      },
      {
        slug: "profile",
        label: "Profile",
        icon: User,
        phase: 6,
        description: "Your details, membership and privacy settings.",
        built: true,
      },
    ],
  },
};

export function hrefFor(config: SurfaceConfig, item: NavItem): string {
  return item.slug ? `${config.basePath}/${item.slug}` : config.basePath;
}

/** Resolve the nav item for a catch-all route segment list; undefined → 404. */
export function resolveSection(
  config: SurfaceConfig,
  segments: string[] | undefined,
): NavItem | undefined {
  const slug = segments?.join("/") ?? "";
  return config.items.find((item) => item.slug === slug);
}
