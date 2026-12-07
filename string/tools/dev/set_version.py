"""Gives the program a new version.

    uv run python tools/dev/set_version.py 0.0.3

The version is written in one place, pyproject.toml: the program reads it from there (the command
line's --version, the page's title), and so does the build of the manual. The READMEs name it
too, in their link to that version's zip. This writes the new version into all of them.

What is left to do afterwards, from the string folder:

    uv lock                                   the lock file names the version too
    uv sync                                   so that the program says the new one
    uv run python tools/dev/build_manual.py   the three manuals (their pictures show the version: take them again first)
    uv run pytest                             holds the documents to the version

A release of a version is the tag v<version> of the public repository; the zip GitHub makes of
that tag is what the documents lead to.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
READMES = ("README.md", "README.en.md", "README.ja.md")
_VERSION = re.compile(r'^(version\s*=\s*")([^"]+)(")', re.MULTILINE)


def write(root: Path, version: str) -> list[str]:
    """Writes `version` into pyproject.toml and the READMEs under `root` (the repository);
    the files that were changed, by their paths from the root."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        sys.exit(f"'{version}' is not a version: three numbers with dots between them, as 0.0.3")
    project = root / "string" / "pyproject.toml"
    text = project.read_text(encoding="utf-8")
    found = _VERSION.search(text)
    if not found:
        sys.exit(f"{project}: no version is written there")
    old = found.group(2)
    changed = []
    for path, new in [(project, _VERSION.sub(lambda m: m.group(1) + version + m.group(3), text, count=1))] + [
            (root / folder / name, (root / folder / name).read_text(encoding="utf-8").replace(old, version))
            for folder in ("", "string") for name in READMES]:
        if new != path.read_text(encoding="utf-8"):
            path.write_text(new, encoding="utf-8", newline="\n")
            changed.append(path.relative_to(root).as_posix())
    return changed


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: python tools/dev/set_version.py <version>, as 0.0.3")
    changed = write(ROOT, sys.argv[1])
    print(f"version {sys.argv[1]}: " + (", ".join(changed) if changed else "nothing had to be changed"))
    print("now: uv lock, uv sync, the manual's pictures and uv run python tools/dev/build_manual.py, uv run pytest")


if __name__ == "__main__":
    main()
