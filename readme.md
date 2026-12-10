# GeoResilienceOnto documentation site

Source of https://ontology.geo-resilience.com/, the documentation of GeoResilienceOnto and of its predecessor GeoOutageOnto. Both https://purl.archive.org/geooutageonto/ (the namespace of the ontology's terms) and https://purl.archive.org/georesilience/ontology redirect here. The pages are generated with [WIDOCO](https://github.com/dgarijo/Widoco) and served by GitHub Pages from the root of `main`.

## Layout

| Path | Contents |
|---|---|
| `/` | The latest release, GeoResilienceOnto 1.2: a copy of `1.2/`. Term IRIs land here. |
| `/1.3-beta/` | GeoResilienceOnto 1.3 Beta, a draft whose terms may still change |
| `/1.2/` | GeoResilienceOnto 1.2 |
| `/1.1/` | GeoOutageOnto 1.1, archived as it was published |
| `/1.0/` | GeoOutageOnto 1.0, archived as it was published |
| `site-versions.js` | Generated list of the versions and the terms each defines |
| `_build/` | The build script and the WIDOCO configuration of each version (not published) |

Each page lists all versions in its header and, except on the latest release, says which version it shows. The 1.2 and 1.3 Beta pages include a changelog against the previous version.

A term IRI such as `https://purl.archive.org/geooutageonto/#County` arrives at `/#County` and scrolls to the term. When the latest release does not define the term, the page moves to the version that does: a term new in 1.3 goes to `/1.3-beta/`, and a GeoOutageOnto 1.1 term that 1.2 removed or renamed goes to `/1.1/`. GeoOutageOnto 1.0 used a different namespace (`https://ucf-henat.github.io/GeoOutageOnto/#`), which no longer resolves.

## Rebuilding

`_build/build_site.py` regenerates the 1.2 and 1.3 Beta pages from the ontology files in the GeoResilienceKG repository (branches `1.2` and `1.3_Beta`), copies the latest release to the root, rewrites `site-versions.js`, and patches every page, including the archived ones. It needs Python 3.9+, Java 11 or later, and the WIDOCO 1.4.25 jar.

```bash
git -C ../GeoResilienceKG fetch                      # the script reads origin/1.2 and origin/1.3_Beta
python _build/build_site.py --java "<path to Java 11+>/bin/java.exe"
python _build/build_site.py --java ... --only 1.3-beta   # just the beta, after it changes
python -m http.server                                # preview at http://localhost:8000/
```

The GeoResilienceKG checkout and the WIDOCO jar are looked for next to this repository; `--grkg` and `--widoco` (or `WIDOCO_JAR`, and `WIDOCO_JAVA` for Java) point elsewhere.

To release a version (for example 1.3): add a WIDOCO config for it in `_build/`, update its entry in `VERSIONS` in `build_site.py` (its source branch, label, and status), set `LATEST` to it, and rebuild. The previous latest release then keeps its own folder.
