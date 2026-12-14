import { notFound } from "next/navigation";

import { UiKitPage } from "@/_pages/ui-kit";

/** Витрина компонентов `shared/ui`. В production-сборке маршрута нет. */
export default function Page() {
  if (process.env.NODE_ENV === "production") notFound();
  return <UiKitPage />;
}
