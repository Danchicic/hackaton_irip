import { Suspense } from "react";
import type { Metadata } from "next";

import { TeacherAssignmentPage } from "@/_pages/teacher-assignment";
import { LoadingState } from "@/shared/ui/states";

export const metadata: Metadata = { title: "Работа" };

async function Content({ params }: { params: PageProps<"/teacher/assignments/[id]">["params"] }) {
  const { id } = await params;
  return <TeacherAssignmentPage assignmentId={id} />;
}

export default function Page({ params }: PageProps<"/teacher/assignments/[id]">) {
  // params — данные запроса: при cacheComponents читаются внутри Suspense
  return (
    <Suspense fallback={<LoadingState />}>
      <Content params={params} />
    </Suspense>
  );
}
