import { Suspense } from "react";
import type { Metadata } from "next";

import { TeacherAssignmentEditPage } from "@/_pages/teacher-assignment-edit";
import { LoadingState } from "@/shared/ui/states";

export const metadata: Metadata = { title: "Редактирование работы" };

async function EditRoute({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TeacherAssignmentEditPage id={id} />;
}

export default function Page({ params }: PageProps<"/teacher/assignments/[id]/edit">) {
  return (
    <Suspense fallback={<LoadingState />}>
      <EditRoute params={params} />
    </Suspense>
  );
}
