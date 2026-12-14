/** Короткое название для крошек: «Лабораторная №3 · REST API…» → «Лабораторная №3». */
export function shortAssignmentTitle(title: string): string {
  const [head] = title.split(" · ");
  return head?.trim() || title;
}
