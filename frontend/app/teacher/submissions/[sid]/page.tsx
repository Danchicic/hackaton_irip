import { Suspense } from "react";
import type { Metadata } from "next";

import { TeacherSubmissionPage } from "@/_pages/teacher-submission";
import { LoadingState } from "@/shared/ui/states";

export const metadata: Metadata = { title: "Работа студента" };

async function Content({ params }: { params: PageProps<"/teacher/submissions/[sid]">["params"] }) {
  const { sid } = await params;
  return <TeacherSubmissionPage submissionId={sid} />;
}

export default function Page({ params }: PageProps<"/teacher/submissions/[sid]">) {
  // params — данные запроса: при cacheComponents читаются внутри Suspense
  return (
    <Suspense fallback={<LoadingState />}>
      <Content params={params} />
    </Suspense>
  );
}
