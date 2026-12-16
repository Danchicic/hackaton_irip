import { http } from "./client";
import { buildUrl } from "./request";

/**
 * Скачивание файла (`GET /api/files/{id}/download`): методичка, своя работа, архив репозитория.
 *
 * Эндпоинт требует `Authorization: Bearer`, а токен живёт только в памяти, поэтому обычная
 * ссылка `<a href>` не подходит. Запрос идёт через общий клиент (refresh на 401), backend
 * отдаёт содержимое файла с того же origin (хранилище наружу не публикуется), ответ
 * сохраняется как blob под исходным именем файла.
 */
export async function downloadFile(fileId: string, fileName: string): Promise<void> {
  const response = await http.get<Blob>(buildUrl("/api/files/{file_id}/download", { file_id: fileId }), {
    responseType: "blob",
    headers: { Accept: "*/*" },
    timeout: 120_000,
  });
  const url = URL.createObjectURL(response.data);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = fileName;
    link.rel = "noopener";
    document.body.append(link);
    link.click();
    link.remove();
  } finally {
    // даём браузеру начать сохранение до освобождения ссылки
    setTimeout(() => URL.revokeObjectURL(url), 1_000);
  }
}
