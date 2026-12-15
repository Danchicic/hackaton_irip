import { apiGet, apiPost, queryKeys } from "@/shared/api";

/** `GET /api/files/limits` — допустимые типы и размер по `kind`. */
export const fileLimitsQuery = () => ({
  queryKey: queryKeys.files.limits(),
  queryFn: ({ signal }: { signal: AbortSignal }) => apiGet("/api/files/limits", { signal }),
  staleTime: 60 * 60_000,
});

export type SubmissionUploadKind = "submission" | "project_archive";

/** `POST /api/files` (`kind=submission` — документ, `project_archive` — ZIP проекта) с прогрессом 0–100. */
export function uploadSubmissionFile(
  file: File,
  onProgress: (percent: number) => void,
  signal: AbortSignal,
  kind: SubmissionUploadKind = "submission",
) {
  const body = new FormData();
  body.append("kind", kind);
  body.append("file", file);
  return apiPost("/api/files", {
    body,
    signal,
    timeout: 10 * 60_000,
    onUploadProgress: (event) => {
      if (event.total) onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
    },
  });
}
