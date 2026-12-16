"""Build the synthetic ZIP submissions from e2e/fixtures into e2e/fixtures/zips (wrapped in a project folder)."""

from pathlib import Path

from api import ROOT, zip_dir

FIX = ROOT / "e2e" / "fixtures"


def main() -> None:
    out = FIX / "zips"
    out.mkdir(exist_ok=True)
    for app in sorted((FIX / "apps").iterdir()):
        (out / f"{app.name}.zip").write_bytes(zip_dir(app, root_folder=app.name))
    # UI checks (attempts, grade, access): deploy fails fast, no review and no model call
    (out / "ui-no-compose.zip").write_bytes(zip_dir(FIX / "ui" / "no-compose", root_folder="ui-lab"))
    for name in ("template", "sub-a", "sub-b", "sub-c"):
        (out / f"similarity-{name}.zip").write_bytes(zip_dir(FIX / "similarity" / name, root_folder="lab1"))
    for p in sorted(out.iterdir()):
        print(p.relative_to(ROOT), p.stat().st_size)


if __name__ == "__main__":
    main()
