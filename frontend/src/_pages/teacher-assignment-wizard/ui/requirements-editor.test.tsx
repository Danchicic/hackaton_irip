import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useQuery } from "@tanstack/react-query";

import { draftQuery } from "@/features/assignment-draft";
import { makeDraft, req } from "@/features/assignment-draft/test/fixtures";
import { installDomPolyfills } from "@/shared/lib/test/dom-polyfills";
import { mockHttp, problem, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { RequirementsEditor } from "./requirements-editor";

beforeAll(installDomPolyfills);

/** Черновик из кэша Query, как на странице мастера. */
function Harness() {
  const draft = useQuery(draftQuery("a1"));
  return draft.data ? <RequirementsEditor draft={draft.data} /> : null;
}

/** Backend-заглушка черновика с изменяемым списком требований. */
function backend() {
  let draft = makeDraft();
  let seq = 0;
  return mockHttp((r) => {
    const base = "/teacher/assignments/a1/draft";
    if (r.method === "GET" && r.url === base) return reply(200, draft);
    if (r.method === "POST" && r.url === `${base}/requirements`) {
      const body = r.data as { text: string; check_hint: string | null };
      if (!body.text.trim()) return problem(422, "requirement.text.empty");
      const created = { ...req(`new-${++seq}`, body.text), check_hint: body.check_hint };
      draft = { ...draft, requirements: [...draft.requirements, created] };
      return reply(201, created);
    }
    if (r.method === "PATCH" && r.url.startsWith(`${base}/requirements/`)) {
      const rid = r.url.split("/").pop();
      const body = r.data as { text: string };
      draft = { ...draft, requirements: draft.requirements.map((x) => (x.id === rid ? { ...x, ...body } : x)) };
      return reply(200, draft.requirements.find((x) => x.id === rid));
    }
    if (r.method === "DELETE") {
      const rid = r.url.split("/").pop();
      draft = { ...draft, requirements: draft.requirements.filter((x) => x.id !== rid) };
      return reply(204);
    }
    if (r.method === "PUT" && r.url === `${base}/requirements/order`) {
      const { ids } = r.data as { ids: string[] };
      draft = { ...draft, requirements: ids.map((id) => draft.requirements.find((x) => x.id === id)!) };
      return reply(200, { items: draft.requirements });
    }
    return reply(404);
  });
}

const texts = () =>
  within(screen.getByRole("region", { name: "Требования" }))
    .getAllByRole("listitem")
    .map((li) => li.textContent);

describe("RequirementsEditor (wizard step 2)", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("adds a requirement through the 3а dialog", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<Harness />);
    expect(await screen.findByText("3 пункта")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Добавить требование" }));
    const dialog = await screen.findByRole("dialog", { name: "Новое требование" });
    expect(within(dialog).getByText("Появится в списке четвёртым пунктом.")).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Добавить" }));
    expect(await within(dialog).findByText("Введите формулировку")).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("Формулировка"), "Все эндпоинты описаны в OpenAPI");
    await user.type(within(dialog).getByLabelText(/Как проверять/), "Есть openapi.json");
    await user.click(within(dialog).getByRole("button", { name: "Добавить" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText("Все эндпоинты описаны в OpenAPI")).toBeInTheDocument();
    expect(screen.getByText("4 пункта")).toBeInTheDocument();
    expect(server.calls).toContainEqual(
      expect.objectContaining({
        method: "POST",
        data: { text: "Все эндпоинты описаны в OpenAPI", check_hint: "Есть openapi.json" },
      }),
    );
  });

  it("edits, reorders and deletes requirements from the item menu", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<Harness />);
    await screen.findByText("3 пункта");

    // правка
    await user.click(screen.getByRole("button", { name: "Действия: требование 3" }));
    await user.click(await screen.findByRole("menuitem", { name: "Изменить" }));
    const dialog = await screen.findByRole("dialog", { name: "Изменить требование" });
    const field = within(dialog).getByLabelText("Формулировка");
    await user.clear(field);
    await user.type(field, "Покрытие тестами не ниже 80 %");
    await user.click(within(dialog).getByRole("button", { name: "Сохранить" }));
    expect(await screen.findByText("Покрытие тестами не ниже 80 %")).toBeInTheDocument();

    // порядок: первый пункт вниз
    await user.click(screen.getByRole("button", { name: "Действия: требование 1" }));
    await user.click(await screen.findByRole("menuitem", { name: "Опустить ниже" }));
    await waitFor(() => expect(texts()[0]).toContain("Реализованы CRUD-эндпоинты"));
    expect(server.calls).toContainEqual(
      expect.objectContaining({ method: "PUT", data: { ids: ["r2", "r1", "r3"] } }),
    );

    // удаление
    await user.click(screen.getByRole("button", { name: "Действия: требование 2" }));
    await user.click(await screen.findByRole("menuitem", { name: "Удалить" }));
    await waitFor(() => expect(screen.getByText("2 пункта")).toBeInTheDocument());
    expect(screen.queryByText("В репозитории есть README с инструкцией запуска")).not.toBeInTheDocument();
    expect(server.calls).toContainEqual(
      expect.objectContaining({ method: "DELETE", url: "/teacher/assignments/a1/draft/requirements/r1" }),
    );
  });
});
