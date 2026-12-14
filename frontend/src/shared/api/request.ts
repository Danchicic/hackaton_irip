import type { AxiosRequestConfig } from "axios";

import { API_BASE_URL } from "@/shared/config";

import { http } from "./client";
import type { components, paths } from "./schema";

/**
 * Типизированные запросы по OpenAPI (`docs/api/openapi.json` → `schema.d.ts`, `pnpm gen:api`).
 * Путь пишется как в OpenAPI (`/api/teacher/assignments/{id}`), тело, query и ответ
 * выводятся из схемы — ручные DTO не нужны.
 *
 * ```ts
 * const me = await apiGet("/api/me");
 * await apiPost("/api/auth/login", { body: { login, password }, skipAuthRefresh: true });
 * await apiGet("/api/teacher/assignments/{assignment_id}", { path: { assignment_id: id } });
 * ```
 */

type HttpMethod = "get" | "post" | "put" | "patch" | "delete";

/** Схема OpenAPI по имени: `ApiSchema<"Me">`. */
export type ApiSchema<Name extends keyof components["schemas"]> = components["schemas"][Name];

export type ApiPath = keyof paths;

export type PathsWith<M extends HttpMethod> = {
  [P in ApiPath]: paths[P] extends Record<M, infer Op> ? ([Op] extends [never | undefined] ? never : P) : never;
}[ApiPath];

type Operation<P extends ApiPath, M extends HttpMethod> = NonNullable<paths[P][M & keyof paths[P]]>;

type SuccessStatus = 200 | 201 | 202 | 204;

type JsonContent<R> = R extends { content: { "application/json": infer C } } ? C : undefined;

/** Тип успешного ответа операции. */
export type ApiResponse<P extends ApiPath, M extends HttpMethod> =
  Operation<P, M> extends { responses: infer R }
    ? { [S in keyof R]: S extends SuccessStatus ? JsonContent<R[S]> : never }[keyof R]
    : never;

/** Тип тела запроса операции (JSON или multipart). */
export type ApiRequestBody<P extends ApiPath, M extends HttpMethod> =
  Operation<P, M> extends { requestBody?: { content: infer C } }
    ? C extends { "application/json": infer J }
      ? J
      : C extends { "multipart/form-data": unknown }
        ? FormData
        : never
    : never;

type Params<P extends ApiPath, M extends HttpMethod> =
  Operation<P, M> extends { parameters: infer Prm } ? Prm : Record<string, never>;

export type ApiQuery<P extends ApiPath, M extends HttpMethod> =
  Params<P, M> extends { query?: infer Q } ? NonNullable<Q> : never;

export type ApiPathParams<P extends ApiPath, M extends HttpMethod> =
  Params<P, M> extends { path?: infer Pp } ? NonNullable<Pp> : never;

type HasRequired<T> = [T] extends [never] ? false : Record<string, never> extends T ? false : true;

type ExtraConfig = Pick<
  AxiosRequestConfig,
  "signal" | "skipAuthRefresh" | "onUploadProgress" | "headers" | "timeout"
>;

export type RequestOptions<P extends ApiPath, M extends HttpMethod> = ExtraConfig &
  (HasRequired<ApiPathParams<P, M>> extends true
    ? { path: ApiPathParams<P, M> }
    : { path?: ApiPathParams<P, M> }) &
  ([ApiQuery<P, M>] extends [never] ? { query?: never } : { query?: ApiQuery<P, M> }) &
  ([ApiRequestBody<P, M>] extends [never] ? { body?: never } : { body: ApiRequestBody<P, M> });

type OptionsArg<P extends ApiPath, M extends HttpMethod> =
  HasRequired<ApiPathParams<P, M>> extends true
    ? [options: RequestOptions<P, M>]
    : [ApiRequestBody<P, M>] extends [never]
      ? [options?: RequestOptions<P, M>]
      : [options: RequestOptions<P, M>];

/** `/api/teacher/assignments/{id}` + `{id}` → `/teacher/assignments/42` (baseURL уже `/api`). */
export function buildUrl(path: string, params?: Record<string, unknown>): string {
  const withParams = path.replace(/\{(\w+)\}/g, (_, key: string) => {
    const value = params?.[key];
    if (value === undefined || value === null) throw new Error(`Missing path param "${key}" for ${path}`);
    return encodeURIComponent(String(value));
  });
  return withParams.startsWith(API_BASE_URL) ? withParams.slice(API_BASE_URL.length) || "/" : withParams;
}

async function request<P extends ApiPath, M extends HttpMethod>(
  method: M,
  path: P,
  options: Partial<RequestOptions<P, M>> = {},
): Promise<ApiResponse<P, M>> {
  const { path: pathParams, query, body, ...config } = options as {
    path?: Record<string, unknown>;
    query?: Record<string, unknown>;
    body?: unknown;
  } & ExtraConfig;
  const response = await http.request<ApiResponse<P, M>>({
    method,
    url: buildUrl(path, pathParams),
    params: query,
    data: body,
    // массивы в query — повтором ключа: group_id=1&group_id=2
    paramsSerializer: { indexes: null },
    ...config,
  });
  return response.data;
}

export const apiGet = <P extends PathsWith<"get">>(path: P, ...[options]: OptionsArg<P, "get">) =>
  request("get", path, options);

export const apiPost = <P extends PathsWith<"post">>(path: P, ...[options]: OptionsArg<P, "post">) =>
  request("post", path, options);

export const apiPut = <P extends PathsWith<"put">>(path: P, ...[options]: OptionsArg<P, "put">) =>
  request("put", path, options);

export const apiPatch = <P extends PathsWith<"patch">>(path: P, ...[options]: OptionsArg<P, "patch">) =>
  request("patch", path, options);

export const apiDelete = <P extends PathsWith<"delete">>(path: P, ...[options]: OptionsArg<P, "delete">) =>
  request("delete", path, options);
