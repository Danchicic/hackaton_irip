"use client";

import { useState } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { ReactQueryDevtools } from "@tanstack/react-query-devtools";

import { useSessionIsolation } from "@/shared/auth";
import { Toaster } from "@/shared/ui/sonner";

import { createQueryClient } from "./query-client";

/** Очистка закрытых данных при смене пользователя и возврате из back-forward cache. */
function SessionIsolation() {
  useSessionIsolation();
  return null;
}

/** Провайдеры всего приложения: кэш серверных данных и тосты. */
export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(createQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <SessionIsolation />
      {children}
      <Toaster position="bottom-right" />
      {process.env.NODE_ENV === "development" && <ReactQueryDevtools buttonPosition="bottom-left" />}
    </QueryClientProvider>
  );
}
