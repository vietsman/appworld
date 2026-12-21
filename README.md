# AppWorld Revival store

Static store for the BlackBerry World replacement client, served by GitHub
Pages at <https://vietsman.github.io/appworld/>.

`catalog.json` is the source of truth (sample data). `tools/generate.py`
derives the ClientAPI-style XML pages, placeholder icons/screenshots and the
landing page into `_site/`, which the GitHub Actions workflow publishes.

## Layout

| Path | Contents |
|---|---|
| `catalog.json` | Store, segments, categories, vendors and 12 sample apps |
| `tools/generate.py` | Generator for `_site/` |
| `.github/workflows/pages.yml` | Build + deploy to GitHub Pages on push to `main` |
| `_site/` | Generated output (git-ignored) |

## Endpoints (static)

| URL | Contents |
|---|---|
| `/catalog.json` | Machine catalog for the client |
| `/storeconfig.xml` | Client settings (hosts, deep links, cache) |
| `/ClientAPI/usfpage/<segment>.xml` | Store home per segment (`apps`, `games`, `music`, `video`) |
| `/ClientAPI/contentpage/<id>.xml` | App details |
| `/ClientAPI/categorypage/<id>.xml` | Category listing |
| `/ClientAPI/vendorpage/<id>.xml` | Vendor listing |
| `/ClientAPI/availablestores.xml` | Store availability |

## Local preview

```sh
python3 tools/generate.py
python3 -m http.server -d _site 8080
```

All content is sample data; app packages are placeholders until the packaging
sub-project produces real `.bar` files in `packages/`.
