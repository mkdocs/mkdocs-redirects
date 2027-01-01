import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

pytest.importorskip("mkdocs_static_i18n", reason="requires the optional i18n plugin")


class CanonicalLink(HTMLParser):
    url = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel") == "canonical":
            self.url = attrs["href"]


@pytest.mark.parametrize("directory_urls", [True, False])
def test_locale_relative_folder_redirects(tmp_path, directory_urls):
    for language in ("en", "fr"):
        source = tmp_path / "docs" / language
        source.mkdir(parents=True)
        (source / "index.md").write_text("# Home", encoding="utf-8")
        (source / "new.md").write_text("# New", encoding="utf-8")

    (tmp_path / "mkdocs.yml").write_text(
        f"""site_name: Test
use_directory_urls: {str(directory_urls).lower()}
nav:
  - Home: index.md
  - Target: new.md
plugins:
  - i18n:
      docs_structure: folder
      languages:
        - {{locale: en, name: English, build: true, default: true}}
        - {{locale: fr, name: French, build: true}}
  - redirects:
      redirect_maps:
        previous/old.md: new.md#section
        fr/previous/only-french.md: new.md
        en/legacy.md: new.md
        global.md: fr/new.md#section
""",
        encoding="utf-8",
    )
    subprocess.run([sys.executable, "-m", "mkdocs", "build", "--strict"], cwd=tmp_path, check=True)

    site = tmp_path / "site"
    suffix = "/index.html" if directory_urls else ".html"
    for root in (site, site / "fr"):
        link = CanonicalLink()
        old_file = root / f"previous/old{suffix}"
        link.feed(old_file.read_text(encoding="utf-8"))
        assert link.url == ("../../new/#section" if directory_urls else "../new.html#section")
        # The same relative redirect must lead to the document in this language.
        target = Path(old_file.parent, link.url.split("#")[0])
        assert (target / "index.html" if directory_urls else target).is_file()

    assert (site / "fr" / f"previous/only-french{suffix}").is_file()
    assert not (site / f"previous/only-french{suffix}").exists()
    assert not (site / "fr" / "fr").exists()
    assert (site / "en" / f"legacy{suffix}").is_file()
    link = CanonicalLink()
    link.feed((site / f"global{suffix}").read_text(encoding="utf-8"))
    assert link.url == ("../fr/new/#section" if directory_urls else "fr/new.html#section")
    assert not (site / "fr" / f"global{suffix}").exists()


@pytest.mark.parametrize("specific_first", [True, False])
def test_localized_aliases_preserve_existing_urls(tmp_path, specific_first):
    docs = tmp_path / "docs"
    for lang in ("en", "fr"):
        (docs / lang).mkdir(parents=True)
        (docs / lang / "index.md").write_text(f"# {lang}", encoding="utf-8")
    (docs / "common.md").write_text("# Shared page", encoding="utf-8")
    (docs / "fr" / "kept.md").write_text("# Real French content", encoding="utf-8")
    specific = "fr/old.md: https://example.org/french"
    generic = "old.md: common.md"
    first, second = (specific, generic) if specific_first else (generic, specific)
    (tmp_path / "mkdocs.yml").write_text(
        f"""site_name: Test
plugins:
  - i18n:
      docs_structure: folder
      languages:
        - {{locale: en, name: English, build: true, default: true}}
        - {{locale: fr, name: French, build: true}}
        - {{locale: de, name: German, build: false}}
  - redirects:
      redirect_maps:
        {first}
        {second}
        kept.md: common.md
        de/retired.md: https://example.org/retired
        de/retired-internal.md: common.md
        external.md: https://example.org/general
""",
        encoding="utf-8",
    )
    subprocess.run([sys.executable, "-m", "mkdocs", "build", "--strict"], cwd=tmp_path, check=True)
    site = tmp_path / "site"
    expected = {
        "fr/old": "https://example.org/french",
        "old": "../common/",
        "kept": "../common/",
        "de/retired": "https://example.org/retired",
        "de/retired-internal": "../../common/",
        "external": "https://example.org/general",
    }
    for src, expected_url in expected.items():
        link = CanonicalLink()
        link.feed((site / src / "index.html").read_text(encoding="utf-8"))
        assert link.url == expected_url
    assert "Real French content" in (site / "fr/kept/index.html").read_text(encoding="utf-8")
    assert not (site / "fr/external/index.html").exists()
