import { SectionPage, sectionMetadata, sectionParams } from "@/components/layouts/section-page";

type Props = { params: Promise<{ section?: string[] }> };

export const generateStaticParams = () => sectionParams("platform");
export const dynamicParams = false;

export async function generateMetadata({ params }: Props) {
  return sectionMetadata("platform", (await params).section);
}

export default async function Page({ params }: Props) {
  return <SectionPage surface="platform" segments={(await params).section} />;
}
