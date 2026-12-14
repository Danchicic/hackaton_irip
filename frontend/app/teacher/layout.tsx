import { CabinetLayout } from "@/_app/layouts";

export default function TeacherLayout({ children }: LayoutProps<"/teacher">) {
  return <CabinetLayout role="teacher">{children}</CabinetLayout>;
}
