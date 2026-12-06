const dateFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function formatDate(iso: string | null | undefined): string {
  return iso ? dateFmt.format(new Date(iso)) : "—";
}

export function formatDateTime(iso: string | null | undefined): string {
  return iso ? dateTimeFmt.format(new Date(iso)) : "—";
}

export function formatRelative(iso: string): string {
  const diff = Date.now() - Date.parse(iso);
  const minutes = Math.round(diff / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return formatDate(iso);
}

/** Status → badge tone, shared across the product (DESIGN_SYSTEM.md §6). */
export function statusTone(status: string): "success" | "warning" | "danger" | "neutral" | "info" {
  switch (status) {
    case "active":
    case "ready":
      return "success";
    case "trial":
    case "pending":
      return "info";
    case "past_due":
    case "expired":
      return "warning";
    case "suspended":
    case "closed":
    case "rejected":
    case "revoked":
      return "danger";
    default:
      return "neutral";
  }
}

export function humanize(value: string): string {
  return value.replace(/[_.]/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}
