import asyncio
import csv
import getpass
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import typer
from dishka import AsyncContainer

from skillproof.application.academic.demo import DemoBuilder
from skillproof.application.academic.organizer import OrganizerSeeder, new_kit
from skillproof.application.academic.seed import SeedImporter, UserAdminService
from skillproof.domain.common.errors import DomainError
from skillproof.domain.identity.entities import Role
from skillproof.presentation.cli.openapi import DEFAULT_PATH, dump_openapi, render_openapi
from skillproof.presentation.cli.seed_file import load_seed, parse_seed

app = typer.Typer(help="SkillProof backend CLI", no_args_is_help=True)


def _run[T](action: Callable[[AsyncContainer], Awaitable[T]]) -> T:
    """Run a scenario inside a REQUEST scope of the same DI container the API uses."""
    from skillproof.config import get_settings
    from skillproof.infrastructure.db.mapping import map_entities
    from skillproof.infrastructure.logging import configure_logging
    from skillproof.ioc import build_container

    settings = get_settings()
    configure_logging(settings.log_format, settings.log_level)
    map_entities()

    async def main() -> T:
        container = build_container(settings=settings)
        try:
            async with container() as request:
                return await action(request)
        finally:
            await container.close()

    try:
        return asyncio.run(main())
    except DomainError as exc:
        typer.secho(f"{exc.code}: {exc.detail}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from exc


@app.command("import")
def import_seed(
    file: Path = typer.Option(..., "--file", "-f", exists=True, dir_okay=False, help="YAML, см. seed.example.yaml"),
    skip_memory: bool = typer.Option(False, "--skip-memory", help="Не отправлять memory_rules в агентный сервис"),
) -> None:
    """Завести институты, группы, дисциплины, семестры, пользователей и нагрузку (идемпотентно)."""
    data = load_seed(file)

    async def action(c: AsyncContainer) -> Any:
        importer = await c.get(SeedImporter)
        return await importer.import_seed(data, sync_memory=not skip_memory)

    report = _run(action)
    typer.echo(
        f"users: created {report.created_users}, updated {report.updated_users}; "
        f"memory rules: {report.memory_rules} (errors {report.memory_errors})"
    )
    if report.generated_passwords:
        out = file.with_name(f"{file.stem}.passwords.csv")
        with out.open("a", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            for login, password in report.generated_passwords.items():
                writer.writerow([login, password])
        typer.echo(f"generated passwords: {len(report.generated_passwords)} → {out}")


@app.command("seed")
def seed(file: Path = typer.Argument(..., exists=True, dir_okay=False)) -> None:
    """Синоним `import --file`."""
    import_seed(file=file, skip_memory=False)


@app.command("demo")
def demo() -> None:
    """Создать демонстрационные работы, сдачи, результаты проверки и оценки (по макету)."""

    async def action(c: AsyncContainer) -> Any:
        return await (await c.get(DemoBuilder)).build()

    report = _run(action)
    typer.echo(f"assignments: {report.assignments}, submissions: {report.submissions}")
    if report.skipped:
        typer.echo("already present: " + "; ".join(report.skipped))


@app.command("organizer")
def organizer(
    kit: Path = typer.Option(..., "--kit", exists=True, file_okay=False, help="Папка organizer-kit с seed.yaml"),
) -> None:
    """Стенд организатора: учётные записи, задания и синтетические работы набора (идемпотентно).

    Пароли новых учётных записей — из SKILLPROOF_TEACHER_PASSWORD и SKILLPROOF_STUDENT_PASSWORD.
    """
    import os

    import yaml

    raw: dict[str, Any] = yaml.safe_load((kit / "seed.yaml").read_text(encoding="utf-8")) or {}
    passwords = {
        Role.TEACHER: os.environ.get("SKILLPROOF_TEACHER_PASSWORD", ""),
        Role.STUDENT: os.environ.get("SKILLPROOF_STUDENT_PASSWORD", ""),
    }
    for role, value in passwords.items():
        if len(value) < 8:
            typer.secho(
                f"password for {role.value} accounts must be at least 8 characters", fg=typer.colors.RED, err=True
            )
            raise typer.Exit(2)
    data = new_kit(parse_seed(raw.get("structure") or {}), raw.get("assignments") or [], kit)

    async def action(c: AsyncContainer) -> Any:
        return await (await c.get(OrganizerSeeder)).run(data, passwords)

    report = _run(action)
    typer.echo(f"users created: {report.created_users}")
    for title in report.assignments_created:
        typer.echo(f"assignment created: {title}")
    typer.echo(
        f"assignments kept: {len(report.assignments_kept)}; deadlines extended: {len(report.deadlines_extended)}"
    )
    for item in report.submissions_created:
        typer.echo(f"work submitted: {item}")
    typer.echo(f"works kept: {report.submissions_kept}")


@app.command("set-password")
def set_password(login: str = typer.Option(..., "--login")) -> None:
    """Сбросить пароль пользователя (сценарий «Забыли пароль?»)."""
    password = getpass.getpass("New password: ")
    if len(password) < 8:
        typer.secho("password must be at least 8 characters", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)

    async def action(c: AsyncContainer) -> None:
        await (await c.get(UserAdminService)).set_password(login, password)

    _run(action)
    typer.echo("password updated")


@app.command("deactivate-user")
def deactivate_user(login: str = typer.Option(..., "--login")) -> None:
    """Деактивировать пользователя."""

    async def action(c: AsyncContainer) -> None:
        await (await c.get(UserAdminService)).deactivate(login)

    _run(action)
    typer.echo("user deactivated")


@app.command()
def openapi(output: Path = typer.Option(DEFAULT_PATH, "--output", "-o", help="Куда записать схему")) -> None:
    """Сгенерировать OpenAPI-схему API в docs/api/openapi.json."""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(dump_openapi(render_openapi()), encoding="utf-8")
    typer.echo(f"written {output}")
