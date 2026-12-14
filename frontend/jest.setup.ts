import "@testing-library/jest-dom";

import { useSessionStore } from "@/shared/api";

// Компонентные тесты работают без восстановления сессии: запросы не ждут refresh
// (`client.ts`). Тесты сессии сами выставляют нужный статус.
useSessionStore.setState({ status: "anonymous" });
