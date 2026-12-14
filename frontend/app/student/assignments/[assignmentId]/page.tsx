import { Suspense } from "react";
import type { Metadata } from "next";

import { StudentAssignmentPage } from "@/_pages/student-assignment";
import { LoadingState } from "@/shared/ui/states";

export const metadata: Metadata = { title: "Практическая работа" };

type Params = PageProps<"/student/assignments/[assignmentId]">["params"];

async function Content({ params }: { params: Params }) {
  const { assignmentId } = await params;
  return <StudentAssignmentPage assignmentId={assignmentId} />;
}

export default function Page({ params }: PageProps<"/student/assignments/[assignmentId]">) {
  // params и ?view= — данные запроса: при cacheComponents читаются внутри Suspense
  return (
    <Suspense fallback={<LoadingState />}>
      <Content params={params} />
    </Suspense>
  );
}
