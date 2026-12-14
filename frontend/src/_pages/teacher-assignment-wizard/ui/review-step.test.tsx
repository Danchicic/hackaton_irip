import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { makeDraft } from "@/features/assignment-draft/test/fixtures";
import { mockHttp, problem, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { ReviewStep } from "./review-step";

const router = { push: jest.fn(), replace: jest.fn() };
jest.mock("next/navigation", () => ({ useRouter: () => router }));

describe("ReviewStep (wizard step 4)", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("shows the final configuration", () => {
    server = mockHttp(() => reply(404));
    renderWithClient(<ReviewStep draft={makeDraft()} />);

    expect(screen.getByRole("heading", { name: "Лабораторная №3 · REST API сервиса заметок" })).toBeInTheDocument();
    expect(screen.getByText("ИКБО-01-23 · 24 студента")).toBeInTheDocument();
    expect(screen.getByText("18 декабря 2026")).toBeInTheDocument();
    expect(screen.getByText("Ссылка на GitHub")).toBeInTheDocument();
    expect(screen.getByText("Показан студентам")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Финальные требования · 3" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Финальные вопросы · 2" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Изменить требования" })).toHaveAttribute(
      "href",
      "/teacher/assignments/new?step=2&id=a1",
    );
  });

  it("publishes and opens the assignment page", async () => {
    server = mockHttp((req) =>
      req.url === "/teacher/assignments/a1/publish"
        ? reply(200, { assignment_id: "a1", version_id: "v1", version_number: 1, published_at: "2026-12-14T10:00:00Z" })
        : reply(404),
    );
    const user = userEvent.setup();
    renderWithClient(<ReviewStep draft={makeDraft()} />);

    await user.click(screen.getByRole("button", { name: "Опубликовать студентам" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/teacher/assignments/a1"));
    expect(server.calls).toContainEqual(expect.objectContaining({ method: "POST", url: "/teacher/assignments/a1/publish" }));
  });

  it("explains why publishing failed", async () => {
    server = mockHttp(() => problem(409, "assignment.publish.no_requirements"));
    const user = userEvent.setup();
    renderWithClient(<ReviewStep draft={makeDraft({ requirements: [] })} />);

    expect(screen.getByText("Нет ни одного требования — добавьте хотя бы одно.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Опубликовать студентам" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Добавьте хотя бы одно требование");
    expect(router.push).not.toHaveBeenCalled();
  });
});
