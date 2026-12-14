import { WS_PATH } from "@/shared/config";
import { refreshAccessToken, subscribeToAccessToken, useSessionStore } from "@/shared/api";

import { WsClient } from "./ws-client";

/** Единственный WS-клиент приложения. Соединение открывается лениво, при первой подписке. */
export const wsClient = new WsClient({
  url: () => `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}${WS_PATH}`,
  getToken: () => useSessionStore.getState().accessToken,
  onTokenChange: subscribeToAccessToken,
  onAuthError: () => {
    // новый токен придёт через onTokenChange, клиент повторит `auth`
    void refreshAccessToken().catch(() => undefined);
  },
});
