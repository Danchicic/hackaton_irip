import type { ApiSchema } from "@/shared/api";
import { formatCount, WORDS } from "@/shared/lib/plural";
import { DownloadButton } from "@/shared/ui/download-button";
import { FileTile } from "@/shared/ui/file-tile";

/** Плашка методички: «lab3_metodichka.pdf · Методичка · 14 страниц» и «Скачать». Число страниц — только если известно. */
export function MethodologyTile({ file, className }: { file: ApiSchema<"FileInfo">; className?: string }) {
  const meta = ["Методичка", file.page_count !== null && formatCount(file.page_count, WORDS.page)]
    .filter(Boolean)
    .join(" · ");
  return (
    <FileTile
      className={className}
      name={file.original_name}
      meta={meta}
      action={<DownloadButton fileId={file.id} fileName={file.original_name} />}
    />
  );
}
