import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { SectionPlaceholder } from "@/components/layouts/section-placeholder";
import { resolveSection, SURFACES, type Surface } from "@/config/navigation";

/** Every surface route that exists in the navigation, pre-rendered at build time. */
export function sectionParams(surface: Surface): { section: string[] }[] {
  return SURFACES[surface].items
    .filter((item) => !item.built)
    .map((item) => ({ section: item.slug ? item.slug.split("/") : [] }));
}

export function sectionMetadata(surface: Surface, segments: string[] | undefined): Metadata {
  const item = resolveSection(SURFACES[surface], segments);
  return { title: item ? `${item.label} · ${SURFACES[surface].title}` : "Not found" };
}

export function SectionPage({ surface, segments }: { surface: Surface; segments: string[] | undefined }) {
  const item = resolveSection(SURFACES[surface], segments);
  if (!item) notFound();
  return <SectionPlaceholder item={item} />;
}
