import Link from "next/link";

import { routes } from "@/shared/config";
import { EmptyState } from "@/shared/ui/states";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-[560px] px-5 py-20">
      <EmptyState
        title="Страница не найдена"
        description="Проверьте адрес или вернитесь на главную."
        action={<Link href={routes.root()} className="font-medium">На главную</Link>}
      />
    </main>
  );
}
