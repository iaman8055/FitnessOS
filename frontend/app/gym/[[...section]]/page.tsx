import { SectionPage, sectionMetadata, sectionParams } from "@/components/layouts/section-page";

type Props = { params: Promise<{ section?: string[] }> };

export const generateStaticParams = () => sectionParams("gym");
export const dynamicParams = false;

export async function generateMetadata({ params }: Props) {
  return sectionMetadata("gym", (await params).section);
}

export default async function Page({ params }: Props) {
  return <SectionPage surface="gym" segments={(await params).section} />;
}
