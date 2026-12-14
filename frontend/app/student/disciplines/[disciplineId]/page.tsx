import { Suspense } from "react";
import type { Metadata } from "next";

import { StudentDisciplinePage } from "@/_pages/student-discipline";
import { LoadingState } from "@/shared/ui/states";

export const metadata: Metadata = { title: "Предмет" };

type Params = PageProps<"/student/disciplines/[disciplineId]">["params"];

async function Content({ params }: { params: Params }) {
  const { disciplineId } = await params;
  return <StudentDisciplinePage disciplineId={disciplineId} />;
}

export default function Page({ params }: PageProps<"/student/disciplines/[disciplineId]">) {
  // params — данные запроса: при cacheComponents читаются внутри Suspense
  return (
    <Suspense fallback={<LoadingState />}>
      <Content params={params} />
    </Suspense>
  );
}
