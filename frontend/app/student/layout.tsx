import { CabinetLayout } from "@/_app/layouts";

export default function StudentLayout({ children }: LayoutProps<"/student">) {
  return <CabinetLayout role="student">{children}</CabinetLayout>;
}
