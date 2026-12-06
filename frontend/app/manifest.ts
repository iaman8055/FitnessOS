import type { MetadataRoute } from "next";

/** Web app manifest (Phase 17, ADR-041). The member app is what people install. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/m",
    name: "FitnessOS",
    short_name: "FitnessOS",
    description: "Your gym membership, workouts, meals and progress.",
    start_url: "/m?source=pwa",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#101312",
    theme_color: "#101312",
    categories: ["health", "fitness", "lifestyle"],
    icons: [
      { src: "/pwa-icon/192", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/pwa-icon/512", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/pwa-icon/maskable", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: "Today's workout", short_name: "Train", url: "/m/train", icons: [{ src: "/pwa-icon/192", sizes: "192x192" }] },
      { name: "Meals", short_name: "Meals", url: "/m/train/meals", icons: [{ src: "/pwa-icon/192", sizes: "192x192" }] },
      { name: "Progress", short_name: "Progress", url: "/m/progress", icons: [{ src: "/pwa-icon/192", sizes: "192x192" }] },
    ],
  };
}
