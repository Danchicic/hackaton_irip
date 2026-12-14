import { Suspense } from "react";
import type { Metadata } from "next";

import { StudentSubmitPage } from "@/_pages/student-submit";
import { LoadingState } from "@/shared/ui/states";

export const metadata: Metadata = { title: "Сдача работы" };

type Params = PageProps<"/student/assignments/[assignmentId]/submit">["params"];

async function Content({ params }: { params: Params }) {
  const { assignmentId } = await params;
  return <StudentSubmitPage assignmentId={assignmentId} />;
}

export default function Page({ params }: PageProps<"/student/assignments/[assignmentId]/submit">) {
  // params — данные запроса: при cacheComponents читаются внутри Suspense
  return (
    <Suspense fallback={<LoadingState />}>
      <Content params={params} />
    </Suspense>
  );
}
