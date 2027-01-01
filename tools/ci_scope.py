# SPDX-License-Identifier: AGPL-3.0-only
"""Select the full test matrix unless we can prove this is a documentation change."""
import os
from pathlib import PurePosixPath
import re
import subprocess


def presentation(path):
    name = PurePosixPath(path)
    if name.suffix == ".md" or path == ".github/FUNDING.yml":
        return True
    if not path.startswith("docs/"):
        return False
    return (path == "docs/assets/bodies.json"
            or name.suffix in {".html", ".css", ".js", ".svg", ".png", ".gif", ".mp4"})


def needs_matrix(event, ref_type, base):
    # Теги, ручной запуск, новая ветка и неизвестная база всегда проходят полную проверку.
    if (event not in ("push", "pull_request") or ref_type != "branch"
            or not re.fullmatch("[0-9a-f]{40}", base) or base == "0" * 40):
        return True
    # Обе стороны переименования важны, особенно при перемещении кода в документацию.
    result = subprocess.run(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--"],
        stdout=subprocess.PIPE, timeout=30)
    if result.returncode or not result.stdout:
        return True
    paths = result.stdout.rstrip(b"\0").split(b"\0")
    return any(not presentation(os.fsdecode(path)) for path in paths)


if __name__ == "__main__":
    full = needs_matrix(os.getenv("GITHUB_EVENT_NAME"), os.getenv("GITHUB_REF_TYPE"),
                        os.getenv("BASE_SHA", ""))
    print("Full platform matrix" if full else "Presentation only. Package and CORE checks still run.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print("full=" + str(full).lower(), file=output)
