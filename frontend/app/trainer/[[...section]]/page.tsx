import { SectionPage, sectionMetadata, sectionParams } from "@/components/layouts/section-page";

type Props = { params: Promise<{ section?: string[] }> };

export const generateStaticParams = () => sectionParams("trainer");
export const dynamicParams = false;

export async function generateMetadata({ params }: Props) {
  return sectionMetadata("trainer", (await params).section);
}

export default async function Page({ params }: Props) {
  return <SectionPage surface="trainer" segments={(await params).section} />;
}
