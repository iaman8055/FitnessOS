# FitnessOS — Design System

Status: **Phase 0 draft — awaiting approval.** Implemented as Tailwind v4 theme tokens (CSS variables) + themed shadcn/ui components in Phase 1.

## 1. Direction

A premium athletic look: dark obsidian surfaces, crisp cloud-white work areas, and **electric lime used sparingly** as the single accent for primary actions, active states and "progress" moments. It should feel like a training tool, not a gaming UI: no glows, no neon gradients, minimal glass.

Two moods, one system:
- **Consoles (Platform / Gym / Trainer):** light work surface (Cloud/White) with an Obsidian sidebar, dense but calm data UI.
- **Member PWA:** dark-first (Obsidian/Graphite) with lime highlights; large touch targets; one primary task per screen.

## 2. Color tokens

### Brand primitives
| Token | Hex | Use |
|---|---|---|
| `obsidian` | `#101312` | App chrome, member background, primary text on light |
| `graphite` | `#191F1C` | Raised dark surfaces (cards in member app, sidebar hover) |
| `graphite-2` | `#232A26` | Dark borders/inputs |
| `lime` | `#C7FF5E` | Primary accent (fills only, see contrast rule) |
| `lime-strong` | `#4D7C0F` | Lime-family **text/icons on light backgrounds** |
| `cloud` | `#F4F5F2` | Console page background |
| `white` | `#FFFFFF` | Cards, tables, inputs on light |
| `border` | `#E5E7EB` | Neutral borders on light |

### Semantic tokens (CSS variables, light / dark)
| Token | Light (consoles) | Dark (member, dark mode) |
|---|---|---|
| `--bg` | cloud `#F4F5F2` | obsidian `#101312` |
| `--surface` | white `#FFFFFF` | graphite `#191F1C` |
| `--surface-muted` | `#ECEEEA` | `#1F2622` |
| `--border` | `#E5E7EB` | `#2A322E` |
| `--text` | `#101312` | `#F4F5F2` |
| `--text-muted` | `#5B625E` | `#A3ABA6` |
| `--primary` (fill) | `#101312` (obsidian button) | `#C7FF5E` (lime button) |
| `--primary-foreground` | `#FFFFFF` | `#101312` |
| `--accent` | `#C7FF5E` | `#C7FF5E` |
| `--accent-foreground` | `#101312` | `#101312` |
| `--accent-text` | `#4D7C0F` | `#C7FF5E` |
| `--success` | `#15803D` | `#4ADE80` |
| `--warning` | `#B45309` | `#FBBF24` |
| `--danger` | `#B91C1C` | `#F87171` |
| `--info` | `#1D4ED8` | `#60A5FA` |
| `--ring` | `#4D7C0F` | `#C7FF5E` |

**Contrast rules (WCAG 2.2 AA):**
- Lime `#C7FF5E` on obsidian ≈ 16:1, and obsidian text on a lime fill ≈ 16:1. ✅
- Lime on white ≈ 1.2:1 ❌ (fails), so **never use lime as text, icon or thin line on light surfaces.** On light, lime appears only as a fill behind obsidian text (badges, progress fill, active nav pill) or as `lime-strong` text (≈ 5:1 on white).
- Body text ≥ 4.5:1, large text/UI components ≥ 3:1. All semantic pairs are verified in a unit test of the token file (Phase 1).

### Data-visualisation palette
Categorical series (max 6 before grouping into "Other"): obsidian/cloud-dependent base `#101312`/`#F4F5F2`, then `#4D7C0F`, `#0E7490`, `#B45309`, `#7C3AED`, `#BE185D`. Lime is reserved for "you/today/target hit" highlighting. Sequential (heatmap, peak hours): 5-step lime ramp on dark `#22301A → #C7FF5E`, and on light `#F0F7E1 → #4D7C0F`. Never encode meaning by colour alone: also use labels, patterns or position.

## 3. Typography

- **Inter** (variable) for UI and data, with `font-feature-settings: "tnum"` on numeric columns, KPIs and timers.
- **Manrope** (700/800) for display headings and big numbers in the member app only.
- Loaded via `next/font` (self-hosted, no layout shift).

| Style | Size / line | Weight |
|---|---|---|
| display | 36/40 (member 32/36) | Manrope 800 |
| h1 | 28/34 | 700 |
| h2 | 22/28 | 600 |
| h3 | 18/24 | 600 |
| body | 15/22 (consoles), 16/24 (member) | 400 |
| small | 13/18 | 400/500 |
| caption/overline | 12/16, +0.04em, uppercase sparingly | 600 |
| kpi | 30/36 tnum | 700 |

## 4. Spacing, radius, elevation, motion

- **Spacing scale:** 4-pt base (`4, 8, 12, 16, 20, 24, 32, 40, 48, 64`). Console density: 16–24 px card padding, 44 px table rows (36 px compact).
- **Radius:** `--radius-sm 8px` (inputs, badges), `--radius 12px` (buttons, cards), `--radius-lg 16px` (dialogs, member cards, sheets), full for pills/avatars.
- **Borders over shadows.** 1 px `--border` is the default separation. Shadows: `sm` (0 1 2 / 6%) for raised cards on hover, `md` (0 8 24 / 10%) for popovers/dialogs only.
- **Motion:** 150 ms (hover/press), 200–250 ms (sheets, dialogs, tab content), `cubic-bezier(.2,.8,.2,1)`. Framer Motion only for: bottom-sheet drags, workout set completion tick, rest-timer ring, page transitions in the member app. Respect `prefers-reduced-motion` (disable non-essential motion).

## 5. Layouts

### Console layout (Platform / Gym / Trainer)
```
┌──────────┬─────────────────────────────────────────────┐
│ ▣ FOS    │  ⌕ Search (⌘K)        Branch ▾   🔔  (avatar)│  top bar 56px, white
│──────────│─────────────────────────────────────────────│
│ Overview │  Page title                   [Secondary][Primary]
│ Members  │  Filters row                                │
│ Plans    │  ┌ KPI ┐┌ KPI ┐┌ KPI ┐┌ KPI ┐               │
│ Payments │  ┌ Chart ──────────────┐┌ Activity ────┐    │
│ ...      │  └─────────────────────┘└──────────────┘    │
│ obsidian │  Table (TanStack)                           │
│ sidebar  │                                             │
│ 248→64px │                                             │
└──────────┴─────────────────────────────────────────────┘
```
- Collapsible obsidian sidebar (248 px ↔ 64 px icons; off-canvas sheet < 1024 px). Active item: lime pill + obsidian text.
- Top bar: global search / command palette (⌘K), branch switcher (gym), notifications, profile/tenant switcher.
- Dashboards: **max 4 KPIs in the first row**, one primary chart, one action/activity list. Secondary metrics go behind tabs or on report pages.

### Member PWA layout
```
┌───────────────────────────┐
│ Good morning, Riya   (◉)  │  safe-area aware header
│ ┌ Today's workout ──────┐ │
│ │ Push · 6 exercises    │ │  one hero card, lime CTA
│ │ [ Start workout ]     │ │
│ └───────────────────────┘ │
│ Nutrition ▸ 1,240/2,100   │  compact progress rows
│ Crowd now: Usually quiet  │
├───────────────────────────┤
│ ⌂ Home  ⚡Train  ↗Progress  ☺Community  ◯Profile │  bottom nav 64px + safe area
└───────────────────────────┘
```
- Bottom nav: Home · Train (workout + nutrition tabs) · Progress · Community · Profile. 44×44 px minimum touch targets.
- Sheets instead of modals; sticky primary action at the bottom of task screens (e.g. "Complete set").

## 6. Components (shadcn/ui, themed)

Button (primary / secondary / ghost / destructive / lime-accent), Input, Select, Combobox, DatePicker, Textarea, Checkbox, Switch, RadioGroup, Form (RHF + Zod), Dialog, Sheet, Drawer (member), Popover, Tooltip, Tabs, Badge (status variants map to membership/lead states), Avatar, Card, KPI Card, Stat Delta, DataTable (TanStack: server-side pagination/sort/filter, column visibility, row actions, sticky header), EmptyState, ErrorState, Skeletons, Toast (sonner), Command palette, Progress ring (calories/protein), Rest timer, Exercise card, Meal card with swap sheet, Leaderboard row, Heatmap (peak hours).

Status badge mapping (consistent everywhere):
| State | Style |
|---|---|
| active / converted / paid | success subtle |
| trial / pending / new | info subtle |
| expiring / partial / follow-up | warning subtle |
| expired / failed / lost / suspended | danger subtle |
| frozen / archived / draft | neutral |

## 7. Required screen states

Every data screen ships with:
1. **Loading:** skeletons matching the final layout (no spinners for whole pages).
2. **Empty:** an illustration-free icon + one sentence explaining what goes here + the primary action ("Add your first membership plan").
3. **Error:** what failed + retry + request id (copyable) for support. Permission errors explain what's missing; `FEATURE_NOT_IN_PLAN` shows the upgrade path for owners and a neutral message for others.
4. **Success feedback:** toast for background-safe actions, inline confirmation for destructive/money actions.
5. **Offline (member PWA):** banner + cached content badge "Saved for offline · updated 2 h ago".

## 8. Accessibility

WCAG 2.2 AA target: keyboard navigation for all console features, visible focus ring (`--ring`, 2 px offset), Radix primitives for ARIA, form errors linked via `aria-describedby`, charts with table/summary alternatives, no information by colour alone, 200% zoom without horizontal scroll, `prefers-reduced-motion` respected. Automated `axe` checks in Playwright on key pages.

## 9. Content & voice

Direct, encouraging, never clinical. Use product language in the member app ("My Workout Plan", "Personalized Fitness Plan", "Fitness Recommendations"). Calorie/protein numbers are always labelled **"estimated target"**. Crowd data is labelled **"Usually busy at this time"** (historical) vs **"Live"** (only where in/out tracking exists).
