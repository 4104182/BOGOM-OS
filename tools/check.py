# SPDX-License-Identifier: AGPL-3.0-only
"""Проверка общей поставки во временной среде."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def _reject_json_constant(token):
    raise ValueError(f"Invalid JSON constant: {token}")

root = Path(__file__).resolve().parents[1]
info = json.loads((root / "versions.json").read_text(), parse_constant=_reject_json_constant)
if sorted(p.name for p in root.glob("BOGOM-*") if p.is_dir()) != info["modules"]:
    raise SystemExit("Неверный состав модулей")
# В истории и записях опытов остаются номера прежних выпусков.
# Сверяем именно ссылки на загрузку текущей версии в обоих языках.
version = info["version"]
download = f"/releases/download/v{version}/BOGOM-OS-{version}.zip"
for name in ("README.md", "README.ru.md", "CORE.md", "CORE.ru.md"):
    if download not in (root / name).read_text(encoding="utf-8"):
        raise SystemExit("Проверьте ссылку на выпуск в " + name)
if version not in (root / "BOGOM-INTELLIGENCE/intelligence.py").read_text(encoding="utf-8"):
    raise SystemExit("Проверьте версию BOGOM INTELLIGENCE")
build = (root / "BOGOM-APP/presence-macos/build.sh").read_text(encoding="utf-8")
for field, value in (("BOGOMRelease", version), ("CFBundleShortVersionString", version.split("-")[0])):
    if build.count(f'"{field}":"{value}"') != 2:
        raise SystemExit("Проверьте " + field + " в приложении и его помощнике")


def run(script, *args):
    with tempfile.TemporaryDirectory() as work:
        return json.loads(subprocess.check_output(
            [sys.executable, "-E", "-s", "-S", "-B", root / script, *args], cwd=work, timeout=30), parse_constant=_reject_json_constant)


status = run("BOGOM-CORE/v2/corectl.py", "status")
if (status["core_release"], status["core_version"], status["mode"], status["identity"]) != (
        info["version"], info["protocol"], "ready", "neutral"):
    raise SystemExit("Проверка CORE не прошла")
demo = run("BOGOM-CORE/v2/local_core.py")
if not (demo["new_boot"] and demo["durable_receipt"]["replayed"] and demo["personal_profile"] == "not_opened"):
    raise SystemExit("Ошибка перезапуска")
turns = run("BOGOM-CONNECTORS/virtual_room.py")["turns"]
if not turns or not all(t["accepted"] for t in turns):
    raise SystemExit("Ошибка подключения")
print("BOGOM OS", info["version"], "OK", len(turns))
