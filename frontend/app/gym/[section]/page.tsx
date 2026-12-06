import { SectionPage, sectionMetadata, sectionParams } from "@/components/layouts/section-page";

type Props = { params: Promise<{ section: string }> };

// Sections not built yet show their roadmap placeholder.
export const generateStaticParams = () =>
  sectionParams("gym")
    .filter((p) => p.section.length === 1)
    .map((p) => ({ section: p.section[0]! }));
export const dynamicParams = false;

export async function generateMetadata({ params }: Props) {
  return sectionMetadata("gym", [(await params).section]);
}

export default async function Page({ params }: Props) {
  return <SectionPage surface="gym" segments={[(await params).section]} />;
}
