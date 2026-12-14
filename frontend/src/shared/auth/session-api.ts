import { apiGet, apiPost, type ApiRequestBody, type ApiSchema } from "@/shared/api";

/** Профиль из `GET /api/me`. */
export type Me = ApiSchema<"Me">;
export type UserRole = Me["role"];
export type LoginCredentials = ApiRequestBody<"/api/auth/login", "post">;

/** `POST /api/auth/login` → access-токен в теле, refresh — httpOnly-cookie. */
export const loginRequest = (body: LoginCredentials) =>
  apiPost("/api/auth/login", { body, skipAuthRefresh: true });

/** `POST /api/auth/logout`: отзыв refresh-токена, cookie очищается. */
export const logoutRequest = () => apiPost("/api/auth/logout", { skipAuthRefresh: true });

export const fetchMe = (signal?: AbortSignal) => apiGet("/api/me", { signal });
