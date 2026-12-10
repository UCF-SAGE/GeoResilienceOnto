#!/usr/bin/env python3
"""Build the versioned GeoResilienceOnto documentation site (https://ontology.geo-resilience.com/).

Layout:
    /              the latest release (a copy of its version folder), where term IRIs land
    /<version>/    one folder per version: 1.3-beta, 1.2, 1.1, 1.0
    /site-versions.js   the list of versions and the terms each defines, used by every page

Versions with a `source` are generated with WIDOCO from the GeoResilienceKG repository; the
others (GeoOutageOnto 1.0 and 1.1) are archived pages that are kept as they are and only patched.
Every page loads site-versions.js, which lists all versions in the page header, shows a notice on
pages other than the latest release, and resolves term fragments: a term IRI such as
https://purl.archive.org/geooutageonto/#County arrives as /#County, which scrolls to the term or,
if this version does not define it, moves to the version that does.

Usage, from the repository root (WIDOCO needs Java 11 or later):
    python _build/build_site.py --java "C:/path/to/jdk-11/bin/java.exe"
    python _build/build_site.py --only 1.3-beta      # rebuild just the beta after it changes
    python _build/build_site.py --only               # no WIDOCO run: re-patch pages, rewrite site-versions.js
The ontology files are read with `git show <ref>:<path>` from the GeoResilienceKG checkout, so run
`git fetch` there first. To add a version, add it to VERSIONS (with its WIDOCO config in _build/)
and set LATEST when it is released.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
BUILD = SITE / "_build"
SITE_URL = "https://ontology.geo-resilience.com"
PURL_NS = "https://purl.archive.org/geooutageonto/#"
HENAT_NS = "https://ucf-henat.github.io/GeoOutageOnto/#"

# Newest first. `source` versions are generated; the rest are archived pages.
VERSIONS = [
    {"key": "1.3-beta", "label": "GeoResilienceOnto 1.3 Beta", "status": "beta", "ns": PURL_NS,
     "source": {"ref": "origin/1.3_Beta", "path": "GeoResilience/Ontology/GeoResilienceOnto_1.3_Beta.ttl"},
     "config": "config-1.3-beta.properties", "previous": "1.2"},
    {"key": "1.2", "label": "GeoResilienceOnto 1.2", "status": "release", "ns": PURL_NS,
     "source": {"ref": "origin/1.2", "path": "GeoResilience/Ontology/GeoResilienceOnto_1.2.ttl"},
     "config": "config-1.2.properties", "previous": "1.1"},
    {"key": "1.1", "label": "GeoOutageOnto 1.1", "status": "archived", "ns": PURL_NS},
    {"key": "1.0", "label": "GeoOutageOnto 1.0", "status": "archived", "ns": HENAT_NS},
]
LATEST = "1.2"

# What WIDOCO writes into a version folder; these are what the site root holds as well.
GENERATED = ["index.html", "406.html", "ontology.jsonld", "ontology.nt", "ontology.owl",
             "ontology.ttl", "provenance", "resources", "sections", "webvowl"]

CROSSREF_LOAD = '$("#crossref").load("sections/crossref-en.html", null, loadHash);'
CROSSREF_HOOK = ('$("#crossref").load("sections/crossref-en.html", null, function () { loadHash(); '
                 'if (window.siteVersions) { siteVersions.resolveHash(); } });')
SCRIPT_TAG = '<script src="/site-versions.js"></script>'
VERSION_ROW = ('<dt>All versions:</dt>\n<dd id="site-versions"><a href="' + SITE_URL
               + '/">See all versions</a></dd>\n')


def by_key(key: str) -> dict:
    return next(v for v in VERSIONS if v["key"] == key)


def page_url(key: str) -> str:
    return f"{SITE_URL}/{key}/"


def git_show(grkg: Path, ref: str, path: str, dest: Path) -> str:
    commit = subprocess.run(["git", "-C", str(grkg), "rev-parse", "--short", ref],
                            check=True, capture_output=True, text=True).stdout.strip()
    data = subprocess.run(["git", "-C", str(grkg), "show", f"{ref}:{path}"],
                          check=True, capture_output=True).stdout
    dest.write_bytes(data)
    return commit


def read_config(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def build_version(v: dict, args: argparse.Namespace, tmp: Path, local_url: str) -> None:
    key = v["key"]
    onto = tmp / f"{key}.ttl"
    commit = git_show(args.grkg, v["source"]["ref"], v["source"]["path"], onto)
    print(f"[{key}] {v['source']['ref']} ({commit}): {v['source']['path']}")

    # WIDOCO downloads the previous version over HTTP (not from a file) to write the changelog, so a
    # copy is served from the local server that main() starts. The copy has no owl:imports: the
    # changelog compares only this ontology's terms, and an import that no longer resolves (1.1's
    # old MDS-Onto IRI) would stop WIDOCO from loading the previous version at all.
    prev_owl = SITE / v["previous"] / "ontology.owl"
    if not prev_owl.is_file():
        sys.exit(f"[{key}] previous version {v['previous']} has no ontology.owl: build it first")
    served = tmp / "serve" / f"{v['previous']}.owl"
    served.write_text(re.sub(r'\s*<owl:imports rdf:resource="[^"]*"\s*/>', "",
                             prev_owl.read_text(encoding="utf-8")), encoding="utf-8")
    prev_uri = f"{local_url}/{v['previous']}.owl"
    lines = [f"previousVersionURI={prev_uri}" if line.startswith("previousVersionURI=") else line
             for line in read_config(BUILD / v["config"])]
    config = tmp / f"{key}.properties"
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")

    out = tmp / f"out-{key}"
    cmd = [args.java, "-Dfile.encoding=UTF-8", "-jar", str(args.widoco), "-ontFile", str(onto), "-outFolder", str(out),
           "-confFile", str(config), "-rewriteAll", "-webVowl", "-lang", "en",
           "-includeAnnotationProperties"]
    # -Dfile.encoding: on Windows, Java would otherwise write the WebVOWL data in cp1252.
    run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if run.returncode != 0 or "Documentation generated successfully" not in run.stdout + run.stderr:
        sys.exit(f"[{key}] WIDOCO failed:\n{run.stdout[-3000:]}\n{run.stderr[-3000:]}")

    dest = SITE / key
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(out, dest)
    (dest / "index-en.html").replace(dest / "index.html")
    (dest / "readme.md").unlink(missing_ok=True)
    # WIDOCO refers to the previous version by the address it loaded it from; use its page instead.
    for f in dest.rglob("*"):
        if f.suffix not in {".html", ".ttl", ".jsonld", ".nt", ".owl", ".json"}:
            continue
        text = f.read_text(encoding="utf-8")
        if prev_uri in text:
            f.write_text(text.replace(prev_uri, page_url(v["previous"])), encoding="utf-8")
    print(f"[{key}] written to {dest.relative_to(SITE)}/")


def copy_latest_to_root() -> None:
    src = SITE / LATEST
    for name in GENERATED:
        target = SITE / name
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
        if (src / name).is_dir():
            shutil.copytree(src / name, target)
        elif (src / name).exists():
            shutil.copy2(src / name, target)
    print(f"[root] copied {LATEST}/ to the site root")


def terms_of(v: dict) -> list[str]:
    crossref = SITE / v["key"] / "sections" / "crossref-en.html"
    ids = re.findall(r'class="entity" id="([^"]+)"', crossref.read_text(encoding="utf-8"))
    # Anchors are local names, or full IRIs where WIDOCO did not know the namespace (1.1).
    return sorted({i[len(v["ns"]):] if i.startswith(v["ns"]) else i for i in ids if ":" not in i
                   or i.startswith(v["ns"])})


def write_versions_js() -> None:
    data = {
        "latest": LATEST,
        "versions": [{k: v[k] for k in ("key", "label", "status", "ns")} for v in VERSIONS],
        "terms": {v["key"]: terms_of(v) for v in VERSIONS},
    }
    js = """/* Generated by _build/build_site.py: do not edit. The site's versions and the terms each defines. */
(function () {
  var SITE = %s;

  function byKey(key) {
    for (var i = 0; i < SITE.versions.length; i++) {
      if (SITE.versions[i].key === key) { return SITE.versions[i]; }
    }
    return null;
  }
  function pathOf(v) { return '/' + v.key + '/'; }
  function pageVersion() {
    var m = location.pathname.match(/^\\/([^\\/]+)\\//);
    return (m && byKey(m[1])) || byKey(SITE.latest);
  }
  function describe(v) {
    if (v.key === SITE.latest) { return ' (latest release)'; }
    if (v.status === 'beta') { return ' (beta)'; }
    return '';
  }

  function render() {
    var page = pageVersion();
    var dd = document.getElementById('site-versions');
    if (dd) {
      dd.innerHTML = SITE.versions.map(function (v) {
        var link = '<a href="' + pathOf(v) + '">' + v.label + '</a>' + describe(v);
        return v.key === page.key ? '<b>' + link + '</b>' : link;
      }).join('<br/>');
    }
    if (page.key !== SITE.latest) {
      var latest = byKey(SITE.latest);
      var note = document.createElement('div');
      note.setAttribute('style', 'border:1px solid #c90;padding:.6em 1em;margin:1em 0;');
      note.innerHTML = 'You are viewing <b>' + page.label + '</b>' +
        (page.status === 'beta' ? ', a draft whose terms may still change' : ', an earlier version') +
        '. The latest release is <a href="/">' + latest.label + '</a>.';
      var head = document.querySelector('.head');
      if (head) { head.insertBefore(note, head.firstChild); }
    }
  }

  // Term IRIs arrive as #LocalName; WIDOCO's anchors are the full IRIs.
  function resolveHash() {
    var hash = location.hash ? decodeURIComponent(location.hash.slice(1)) : '';
    if (!hash || document.getElementById(hash)) { return; }
    var name = hash.split('#').pop().split('/').pop();
    var page = pageVersion();
    var el = document.getElementById(page.ns + name);
    if (el) { el.scrollIntoView(); return; }
    var order = [byKey(SITE.latest)].concat(SITE.versions.filter(function (v) {
      return v.key !== SITE.latest;
    }));
    for (var i = 0; i < order.length; i++) {
      var v = order[i];
      if (v.key !== page.key && SITE.terms[v.key].indexOf(name) >= 0) {
        location.replace((v.key === SITE.latest ? '/' : pathOf(v)) + '#' + encodeURIComponent(name));
        return;
      }
    }
  }

  window.siteVersions = { resolveHash: resolveHash };
  document.addEventListener('DOMContentLoaded', render);
  window.addEventListener('hashchange', resolveHash);
})();
""" % json.dumps(data, indent=1)
    (SITE / "site-versions.js").write_text(js, encoding="utf-8")
    counts = ", ".join(f"{k} {len(t)}" for k, t in data["terms"].items())
    print(f"[site-versions.js] terms per version: {counts}")


def patch_page(index: Path, v: dict) -> None:
    text = index.read_text(encoding="utf-8")
    original = text
    text = text.replace('href="index-en.html"', 'href="index.html"')
    # WIDOCO's placeholder when no issue date is configured, and its image when no license icon is.
    text = re.sub(r"<dt>Issued on:</dt>\s*<dd>Date issued</dd>\s*", "", text)
    text = text.replace('<img src="null" style="border-width:0" alt="License" />', "License")
    text = text.replace(CROSSREF_LOAD, CROSSREF_HOOK)
    if SCRIPT_TAG not in text:
        text = text.replace("</head>", SCRIPT_TAG + "\n</head>", 1)
    if 'id="site-versions"' not in text:
        text, n = re.subn(r"(<dt>Latest version:</dt>\s*<dd>.*?</dd>\s*)", r"\g<1>" + VERSION_ROW.replace("\\", "\\\\"),
                          text, count=1, flags=re.S)
        if n == 0:  # pages without a latest-version row (1.0): put it before the authors
            text = text.replace("<dt>Authors:</dt>", VERSION_ROW + "<dt>Authors:</dt>", 1)
    if v["status"] == "archived":
        # Their own version and latest-version links pointed at github.io addresses that no longer work.
        text = re.sub(r"(<dt>This version:</dt>\s*<dd>).*?(</dd>)",
                      r'\g<1><a href="%s">%s</a>\g<2>' % (page_url(v["key"]), page_url(v["key"])),
                      text, count=1, flags=re.S)
        text = re.sub(r"(<dt>Latest version:</dt>\s*<dd>).*?(</dd>)",
                      r'\g<1><a href="%s/">%s/</a>\g<2>' % (SITE_URL, SITE_URL), text, count=1, flags=re.S)
        text = re.sub(r'("@type":"TechArticle","url":")https://ucf-(?:henat|sage)\.github\.io/GeoOutageOnto/#',
                      r"\g<1>" + page_url(v["key"]), text, count=1)
    for needed in (CROSSREF_HOOK, SCRIPT_TAG, 'id="site-versions"'):
        if needed not in text:
            sys.exit(f"could not patch {index.relative_to(SITE)}: missing {needed[:40]!r}")
    if text != original:
        index.write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--grkg", type=Path, default=SITE.parent / "GeoResilienceKG",
                        help="GeoResilienceKG checkout (default: a sibling folder)")
    parser.add_argument("--java", default=os.environ.get("WIDOCO_JAVA", "java"),
                        help="Java 11+ executable (default: $WIDOCO_JAVA or java)")
    parser.add_argument("--widoco", type=Path,
                        default=Path(os.environ.get("WIDOCO_JAR",
                                                    SITE.parent / "widoco-1.4.25-jar-with-dependencies_JDK-11.jar")),
                        help="WIDOCO jar (default: $WIDOCO_JAR or a sibling of this repository)")
    parser.add_argument("--only", nargs="*", help="generate only these versions; with no names, generate none and just re-patch the pages")
    args = parser.parse_args()

    generated = [v for v in reversed(VERSIONS) if "source" in v and (args.only is None or v["key"] in args.only)]
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "serve").mkdir()
        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(Path(tmp) / "serve")))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        local_url = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            for v in generated:
                build_version(v, args, Path(tmp), local_url)
        finally:
            server.shutdown()
            server.server_close()
    copy_latest_to_root()
    write_versions_js()
    for v in VERSIONS:
        patch_page(SITE / v["key"] / "index.html", v)
    patch_page(SITE / "index.html", by_key(LATEST))
    print("done: preview with `python -m http.server` in the repository root, then open http://localhost:8000/")


if __name__ == "__main__":
    main()
