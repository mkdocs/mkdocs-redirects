"""
Copyright 2019-2022 DataRobot, Inc. and its affiliates.
All rights reserved.
"""
import logging
import os
import posixpath

from mkdocs import utils
from mkdocs.config import config_options
from mkdocs.plugins import BasePlugin
from mkdocs.structure.files import File

log = logging.getLogger("mkdocs.plugin.redirects")


HTML_TEMPLATE = """
<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <title>Redirecting...</title>
    <link rel="canonical" href="{url}">
    <script>var anchor=window.location.hash.substr(1);location.href="{url}"+(anchor?"#"+anchor:"")</script>
    <meta http-equiv="refresh" content="0; url={url}">
</head>
<body>
You're being redirected to a <a href="{url}">new destination</a>.
</body>
</html>
"""


def write_html(site_dir, old_path, new_path):
    """Write an HTML file in the site_dir with a meta redirect to the new page"""
    # Determine all relevant paths
    old_path_abs = os.path.join(site_dir, old_path)
    old_dir = os.path.dirname(old_path)
    old_dir_abs = os.path.dirname(old_path_abs)

    # Create parent directories if they don't exist
    if not os.path.exists(old_dir_abs):
        log.debug("Creating directory '%s'", old_dir)
        os.makedirs(old_dir_abs)

    # Write the HTML redirect file in place of the old file
    log.debug("Creating redirect: '%s' -> '%s'", old_path, new_path)
    content = HTML_TEMPLATE.format(url=new_path)
    with open(old_path_abs, "w", encoding="utf-8") as f:
        f.write(content)


def get_relative_html_path(old_page, new_page, use_directory_urls):
    """Return the relative path from the old html path to the new html path"""
    old_path = get_html_path(old_page, use_directory_urls)
    new_path, new_hash_fragment = _split_hash_fragment(new_page)

    relative_path = posixpath.relpath(new_path, start=posixpath.dirname(old_path))
    if use_directory_urls:
        relative_path = relative_path + "/"

    return relative_path + new_hash_fragment


def get_html_path(path, use_directory_urls):
    """Return the HTML file path for a given markdown file"""
    f = File(path, "", "", use_directory_urls)
    return f.dest_path.replace(os.sep, "/")


class RedirectPlugin(BasePlugin):
    # Any options that this plugin supplies should go here.
    config_scheme = (
        ("redirect_maps", config_options.Type(dict, default={})),  # note the trailing comma
    )

    # Build a list of redirects on file generation
    def on_files(self, files, config, **kwargs):
        self.redirects = self.config.get("redirect_maps", {})

        # Validate user-provided redirect "old files"
        for page_old in self.redirects:
            if not utils.is_markdown_file(page_old):
                log.warning("redirects plugin: '%s' is not a valid markdown file!", page_old)

        # Build a dict of known document pages to validate against later
        self.doc_pages = {}
        for page in files.documentation_pages():  # object type: mkdocs.structure.files.File
            self.doc_pages[page.src_path.replace(os.sep, "/")] = page

    def on_nav(self, nav, config, files, **kwargs):
        # The i18n plugin replaces Files at the end of on_files. Use the same
        # source-path lookup as MkDocs navigation once that collection is final.
        i18n = config["plugins"].get("i18n")
        if getattr(getattr(i18n, "config", None), "docs_structure", None) != "folder":
            return

        locale = i18n.current_language
        page_paths = {page.src_path for page in files.documentation_pages()}
        # Only synthesize a localized source when it would not overwrite a
        # published file or a literal redirect in the user's mapping.
        directory_urls = config["use_directory_urls"]
        reserved = {file.dest_path.replace(os.sep, "/") for file in files}
        reserved.update(get_html_path(old, directory_urls) for old in self.redirects)
        self.doc_pages = {}
        localized = {}
        for old, new in self.redirects.items():
            path, _ = _split_hash_fragment(new)
            if path.lower().startswith(("http://", "https://")):
                # External targets need no localized lookup. Keep the literal
                # source path, including paths for locales no longer built.
                localized[old] = new
                continue
            target_prefix, sep, _ = path.partition("/")
            source_prefix = old.split("/", 1)[0]
            if sep and target_prefix in i18n.build_languages:
                # A literal target in a language folder defines a single
                # redirect. Resolve its published URL during that build.
                if target_prefix != locale:
                    continue
            elif source_prefix in i18n.all_languages:
                # Keep an explicitly configured source URL in place.
                # Resolve an alias for a retired language in the default build.
                source_locale = (
                    source_prefix
                    if source_prefix in i18n.build_languages
                    else i18n.default_language
                )
                if source_locale != locale:
                    continue
            elif not i18n.is_default_language_build:
                old = posixpath.join(locale, old)
                if get_html_path(old, directory_urls) in reserved:
                    continue
            localized[old] = new
            if path:
                page = files.get_file_from_path(path)
                if page is not None and page.src_path in page_paths:
                    self.doc_pages[path] = page
        self.redirects = localized

    # Create HTML files for redirects after site dir has been built
    def on_post_build(self, config, **kwargs):
        # Determine if 'use_directory_urls' is set
        use_directory_urls = config.get("use_directory_urls")

        # Walk through the redirect map and write their HTML files
        for page_old, page_new in self.redirects.items():
            # Need to remove hash fragment from new page to verify existence
            page_new_without_hash, hash = _split_hash_fragment(str(page_new))

            # External redirect targets are easy, just use it as the target path
            if page_new.lower().startswith(("http://", "https://")):
                dest_path = page_new

            elif page_new_without_hash in self.doc_pages:
                file = self.doc_pages[page_new_without_hash]
                dest_path = get_relative_html_path(page_old, file.url + hash, use_directory_urls)

            # If the redirect target isn't external or a valid internal page, throw an error
            # Note: we use 'warn' here specifically; mkdocs treats warnings specially when in strict mode
            else:
                log.warning("Redirect target '%s' does not exist!", page_new)
                continue

            # DO IT!
            write_html(
                config["site_dir"],
                get_html_path(page_old, use_directory_urls),
                dest_path,
            )


def _split_hash_fragment(path):
    """
    Returns (path, hash-fragment)

    "path/to/file#hash" => ("/path/to/file", "#hash")
    "path/to/file"      => ("/path/to/file", "")
    """
    path, hash, after = path.partition("#")
    return path, hash + after
