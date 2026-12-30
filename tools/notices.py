from importlib.metadata import distributions
from pathlib import Path
import sys
import json

sections = ["Shixun / Third-party software notices\n"]
for d in distributions():
    name = d.metadata["Name"]
    if name.lower() in {"pytest", "ruff", "pyinstaller", "pyinstaller-hooks-contrib"}:
        continue
    sections.append(name + " " + d.version)
    for f in d.files or []:
        if (
            f.name.lower().startswith(("license", "copying", "notice"))
            and f.suffix not in (".py", ".pyc", ".exe", ".pyd")
            and f.locate().is_file()
        ):
            sections.append(f.locate().read_text(encoding="utf-8", errors="replace"))
for path in [Path(sys.base_prefix) / "LICENSE.txt", *Path(sys.base_prefix).glob("tcl/*/license.terms")]:
    if path.is_file():
        sections.append(path.read_text(encoding="utf-8", errors="replace"))
for name in [
    "vue",
    "@vue/runtime-core",
    "@vue/runtime-dom",
    "@vue/shared",
    "@vue/reactivity",
    "@lucide/vue",
]:
    folder = Path("web/node_modules") / name
    sections.append(name + " " + json.loads((folder / "package.json").read_text())["version"])
    for f in folder.glob("LICENSE*"):
        sections.append(f.read_text(encoding="utf-8"))
Path("NOTICE.txt").write_text("\n\n".join(sections), encoding="utf-8")
