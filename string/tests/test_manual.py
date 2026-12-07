"""The manuals that are passed on (docs/manual.html, manual.en.html, manual.ja.html) are made from
docs/manual-source/ by tools/dev/build_manual.py: each must be what its source says, with its
pictures in it, and the three languages must say the same things in the same order."""

import importlib.util
import re
import tomllib
from html.parser import HTMLParser
from pathlib import Path

import pytest

STRING = Path(__file__).resolve().parents[1]
DOCS = STRING / "docs"

_spec = importlib.util.spec_from_file_location("build_manual", STRING / "tools" / "dev" / "build_manual.py")
build_manual = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_manual)
LANGUAGES = build_manual.LANGUAGES

# The version is written in one place, pyproject.toml; a release of it is the tag v<version> of
# the public repository, which GitHub hands out as a zip.
VERSION = tomllib.loads((STRING / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
ZIP = f"https://github.com/incheol-kim/emotizer/archive/refs/tags/v{VERSION}.zip"
RELEASES = "https://github.com/incheol-kim/emotizer/releases"
READMES = ("README.md", "README.en.md", "README.ja.md")


def without_pictures(page: str) -> str:
    return re.sub(r"<img [^>]*>", "<img>", page)


def source_of(language: str) -> str:
    return (DOCS / "manual-source" / f"{language}.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_manual_is_built_from_its_source(language):
    built = (DOCS / LANGUAGES[language][1]).read_text(encoding="utf-8")
    assert without_pictures(built) == without_pictures(build_manual.assembled(language)), (
        f"docs/{LANGUAGES[language][1]} is not what docs/manual-source/ says: build it again (tools/dev/build_manual.py)")
    assert f'<html lang="{language}">' in built and "{{" not in without_pictures(built)


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_picture_is_inside_the_manual(language):
    built = (DOCS / LANGUAGES[language][1]).read_text(encoding="utf-8")
    pictures = re.findall(r"<img [^>]*>", built)
    assert len(pictures) > 30
    assert all('src="data:image/webp;base64,' in picture and "data-shot" not in picture for picture in pictures)
    assert all(re.search(r'alt="[^"]{4,}"', picture) for picture in pictures)  # each says what it shows
    assert "http://" not in without_pictures(built) and 'src="http' not in built  # nothing is fetched from elsewhere


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_manual_leads_to_the_others_and_to_its_own_parts(language):
    built = without_pictures((DOCS / LANGUAGES[language][1]).read_text(encoding="utf-8"))
    for code, (_, file) in LANGUAGES.items():
        assert f'href="{file}" lang="{code}"' in built
    assert built.count('aria-current="true"') == 1 and f'lang="{language}" hreflang="{language}" aria-current="true"' in built
    for target in re.findall(r'href="#([\w-]+)"', built):  # every link inside the manual leads somewhere
        assert f'id="{target}"' in built, target


class Skeleton(HTMLParser):
    """What a manual is made of, without its words: its blocks in their order, with their names,
    their classes and their pictures."""
    BLOCKS = {"h1", "h2", "h3", "p", "ul", "ol", "li", "figure", "figcaption", "img", "table", "tr", "th", "td", "pre", "div", "footer", "svg"}

    def __init__(self):
        super().__init__()
        self.blocks, self.links = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.BLOCKS:
            self.blocks.append((tag, attrs.get("id"), attrs.get("class"), attrs.get("data-shot"), attrs.get("data-seconds")))
        if tag == "a" and attrs.get("href", "").startswith("#"):
            self.links.append(attrs["href"])


def skeleton_of(language: str) -> Skeleton:
    made = Skeleton()
    made.feed(source_of(language).split("-->", 1)[1])
    return made


@pytest.mark.parametrize("other", ["en", "ja"])
def test_the_languages_say_the_same_things_in_the_same_order(other):
    korean, translated = skeleton_of("ko"), skeleton_of(other)
    for place, (here, there) in enumerate(zip(korean.blocks, translated.blocks)):
        assert here == there, f"block {place}: ko has {here}, {other} has {there}"
    assert len(korean.blocks) == len(translated.blocks)
    assert sorted(korean.links) == sorted(translated.links)


@pytest.mark.parametrize("language, strength", [("ko", "강도 E·M"), ("en", "Strength E·M"), ("ja", "強さ E·M")])
def test_a_manual_speaks_of_what_the_program_has_now(language, strength):
    source = source_of(language)
    for word in (strength, "--em", "--v", "all:EMV", "--emphasis", "string?", "_emo_002.mid", "incremental",
                 "--attack", "--release", 'id="attack"', 'data-shot="envelope"', 'data-shot="attack-10"', 'data-shot="release-10"',
                 'data-shot="strength-number"', "<td>0.53</td>", "--em 0.9 --v 0.3",
                 'id="bpm"', 'data-shot="bpm"', 'data-shot="bpm-set"', "--bpm 60", "120 bpm"):
        assert word in source, word


def test_the_page_names_in_a_manual_are_the_pages_own():
    """A control is called in a manual what the page calls it in that language (web/i18n.js)."""
    words = (STRING / "web" / "i18n.js").read_text(encoding="utf-8")
    for language, names in (("en", ["Open", "Attack", "Release", "Solo emphasis", "Libraries…", "My style", "Learn style (rules)", "Learn style (neural)", "Material folder",
                                    "Built-in synth", "+ Add row", "Make the probe MIDI", "Open the folder", "Second voice"]),
                            ("ja", ["開く", "アタック", "リリース", "ソロ強調", "ライブラリ…", "マイスタイル", "スタイル学習（ルール）", "スタイル学習（ニューラル）", "素材フォルダ",
                                    "内蔵シンセ", "+ 行を追加", "測定用MIDIを作成", "フォルダを開く", "副旋律"])):
        source = source_of(language)
        for name in names:
            assert f"'{name}'" in words, f"the page does not say {name!r}"
            assert name in source, f"the {language} manual does not say {name!r}"


# --- the READMEs in three languages ------------------------------------------------------------------

def outline(readme: Path) -> list[str]:
    """What a README is made of, without its words: its headings by their depth, its commands, the
    rows of its tables, its lists."""
    kinds, in_code = [], False
    for line in readme.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
            kinds.append("code")
        elif in_code:
            continue
        elif line.startswith("#"):
            kinds.append(line.split(" ", 1)[0])
        elif line.lstrip().startswith("|"):
            kinds.append("row")
        elif re.match(r"\s*(- |\d+\. )", line):
            kinds.append("item")
    return kinds


@pytest.mark.parametrize("folder", [STRING, STRING.parent])
def test_the_readmes_say_the_same_things_in_three_languages(folder):
    korean = outline(folder / "README.md")
    for other in ("README.en.md", "README.ja.md"):
        assert outline(folder / other) == korean, f"{other} in {folder.name} does not follow README.md"
    for name, here in (("README.md", "**한국어**"), ("README.en.md", "**English**"), ("README.ja.md", "**日本語**")):
        first = (folder / name).read_text(encoding="utf-8").splitlines()[0]
        assert here in first and first.count("](README") == 2  # each leads to the other two


@pytest.mark.parametrize("name, manual", [("README.md", "manual.html"), ("README.en.md", "manual.en.html"), ("README.ja.md", "manual.ja.html")])
def test_a_readme_leads_to_the_manual_in_its_language(name, manual):
    for folder in (STRING, STRING.parent):
        assert f"https://incheol-kim.github.io/emotizer/string/docs/{manual}>" in (folder / name).read_text(encoding="utf-8")


def test_whoever_does_not_use_git_is_told_where_the_zip_of_this_version_is():
    for language, (_, file) in LANGUAGES.items():
        # in the quick start, and where starting is described; the source leaves the version to the build
        assert source_of(language).count("archive/refs/tags/v{{version}}.zip") == 2, language
        built = (DOCS / file).read_text(encoding="utf-8")
        assert built.count(ZIP) == 2 and "{{version}}" not in built, language
        assert f'href="{RELEASES}"' in built, language  # the other versions, and what changed in each
    for folder in (STRING, STRING.parent):
        for name in READMES:
            said = (folder / name).read_text(encoding="utf-8")
            assert ZIP in said and f"]({RELEASES})" in said, f"{folder.name}/{name}"
            assert "refs/heads/main.zip" not in said, f"{folder.name}/{name}"  # (the branch as it happens to be is no version)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_manual_says_which_version_it_is_of(language):
    built = (DOCS / LANGUAGES[language][1]).read_text(encoding="utf-8")
    assert f"String Emotizer {VERSION}" in built
    assert "--version" in built  # ... and how to ask the program which one it is


def test_the_program_is_the_version_pyproject_says():
    # (an environment that was not synced after the version was changed still says the old one: uv sync)
    from string_emotizer import __version__
    assert __version__ == VERSION


def test_a_new_version_is_written_where_it_is_named(tmp_path):
    """tools/dev/set_version.py: pyproject.toml and the READMEs' link to the zip, and nothing else."""
    spec = importlib.util.spec_from_file_location("set_version", STRING / "tools" / "dev" / "set_version.py")
    set_version = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(set_version)
    for folder in ("", "string"):
        (tmp_path / folder).mkdir(exist_ok=True)
        for name in READMES:
            (tmp_path / folder / name).write_bytes((STRING.parent / folder / name).read_bytes())
    (tmp_path / "string" / "pyproject.toml").write_bytes((STRING / "pyproject.toml").read_bytes())
    changed = set_version.write(tmp_path, "9.8.7")
    assert sorted(changed) == sorted(["string/pyproject.toml", *READMES, *[f"string/{name}" for name in READMES]])
    assert tomllib.loads((tmp_path / "string" / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == "9.8.7"
    for folder in ("", "string"):
        for name in READMES:
            said = (tmp_path / folder / name).read_text(encoding="utf-8")
            assert "archive/refs/tags/v9.8.7.zip" in said and VERSION not in said, f"{folder}/{name}"
            before = (STRING.parent / folder / name).read_text(encoding="utf-8")
            assert said == before.replace(VERSION, "9.8.7")  # nothing else has changed
    with pytest.raises(SystemExit):
        set_version.write(tmp_path, "next")
