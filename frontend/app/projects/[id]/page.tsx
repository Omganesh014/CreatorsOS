import { notFound } from "next/navigation";

import { ProjectView } from "@/components/project-view";

export default async function ProjectDetailPage(props: PageProps<"/projects/[id]">) {
  const { id } = await props.params;
  if (!id) notFound();
  return <ProjectView projectId={id} />;
}