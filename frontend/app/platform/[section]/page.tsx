import { SectionPage, sectionMetadata, sectionParams } from "@/components/layouts/section-page";

type Props = { params: Promise<{ section: string }> };

// Sections not built yet (plans, billing, reports) show their roadmap placeholder.
export const generateStaticParams = () =>
  sectionParams("platform")
    .filter((p) => p.section.length === 1)
    .map((p) => ({ section: p.section[0]! }));
export const dynamicParams = false;

export async function generateMetadata({ params }: Props) {
  return sectionMetadata("platform", [(await params).section]);
}

export default async function Page({ params }: Props) {
  return <SectionPage surface="platform" segments={[(await params).section]} />;
}
