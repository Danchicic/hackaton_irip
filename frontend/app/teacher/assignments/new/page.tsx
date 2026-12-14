import { Suspense } from "react";
import type { Metadata } from "next";

import { TeacherAssignmentWizardPage } from "@/_pages/teacher-assignment-wizard";
import { LoadingState } from "@/shared/ui/states";

export const metadata: Metadata = { title: "Новая работа" };

export default function Page() {
  // шаг мастера читается из search params на клиенте
  return (
    <Suspense fallback={<LoadingState />}>
      <TeacherAssignmentWizardPage />
    </Suspense>
  );
}
