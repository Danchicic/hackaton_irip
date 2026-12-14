/**
 * Подмена сетевого слоя Axios в тестах: запросы общего клиента `http`
 * обрабатываются функцией-маршрутизатором, сеть не используется.
 *
 * ```ts
 * const server = mockHttp((req) => req.url === "/me" ? reply(200, me) : reply(404));
 * ...
 * server.restore();
 * ```
 */
import { AxiosError, AxiosHeaders, type AxiosAdapter, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";

import { http } from "@/shared/api";

export type MockRequest = {
  method: string;
  url: string;
  headers: AxiosHeaders;
  data: unknown;
  params: unknown;
};

export type MockReply = { status: number; data?: unknown };

export const reply = (status: number, data?: unknown): MockReply => ({ status, data });

/** Problem Details-ответ backend. */
export const problem = (
  status: number,
  code: string,
  extra: { detail?: string; errors?: Array<{ field: string; message: string; code: string }> } = {},
): MockReply => reply(status, { type: "about:blank", title: "Error", status, code, ...extra });

export function mockHttp(handler: (req: MockRequest) => MockReply | Promise<MockReply>) {
  const original = http.defaults.adapter;
  const calls: MockRequest[] = [];

  const adapter: AxiosAdapter = async (config: InternalAxiosRequestConfig) => {
    const req: MockRequest = {
      method: (config.method ?? "get").toUpperCase(),
      url: config.url ?? "",
      headers: AxiosHeaders.from(config.headers),
      data: typeof config.data === "string" ? JSON.parse(config.data) : config.data,
      params: config.params,
    };
    calls.push(req);
    const { status, data } = await handler(req);
    const response: AxiosResponse = {
      status,
      statusText: String(status),
      data,
      headers: {},
      config,
    };
    if (status >= 200 && status < 300) return response;
    throw new AxiosError(`Request failed with status code ${status}`, AxiosError.ERR_BAD_RESPONSE, config, null, response);
  };

  http.defaults.adapter = adapter;
  return {
    calls,
    restore: () => {
      http.defaults.adapter = original;
    },
  };
}
