"""The manual that is passed on (docs/manual.html) is made from docs/manual.src.html by
tools/dev/build_manual.py: it must be what that source says, with its pictures in it."""

import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def words(html: str) -> str:
    """A manual without its pictures and without what it says of where it comes from."""
    html = re.sub(r"<!--.*?-->", "", html, count=1, flags=re.DOTALL)
    return re.sub(r"<img [^>]*>", "<img>", html)


def test_the_manual_is_built_from_its_source():
    source = (DOCS / "manual.src.html").read_text(encoding="utf-8")
    built = (DOCS / "manual.html").read_text(encoding="utf-8")
    assert words(built) == words(source), "docs/manual.html is not what docs/manual.src.html says: build it again (tools/dev/build_manual.py)"


def test_every_picture_is_inside_the_manual():
    built = (DOCS / "manual.html").read_text(encoding="utf-8")
    pictures = re.findall(r"<img [^>]*>", built)
    assert len(pictures) > 30
    assert all('src="data:image/webp;base64,' in picture and "data-shot" not in picture for picture in pictures)
    assert all(re.search(r'alt="[^"]{4,}"', picture) for picture in pictures)  # each says what it shows
    assert "http://" not in words(built) and 'src="http' not in built  # nothing is fetched from elsewhere


def test_the_manual_speaks_of_what_the_program_has_now():
    source = (DOCS / "manual.src.html").read_text(encoding="utf-8")
    for word in ("강도 E·M", "--em", "--v", "all:EMV", "--emphasis", "string?", "_emo_002.mid", "incremental"):
        assert word in source, word
    for target in re.findall(r'href="#([\w-]+)"', source):  # every link inside the manual leads somewhere
        assert f'id="{target}"' in source, target
