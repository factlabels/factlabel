# Fact Label

Fact labels of software models: a summary of their metrics, similar to the [nutrition facts label](https://en.wikipedia.org/wiki/Nutrition_facts_label).

| Folder | Content |
|---|---|
| [packages/factlabel](packages/factlabel/) | Generic core, independent of the kind of model. |
| [packages/fmfactlabel](packages/fmfactlabel/) | FM Fact Label: metrics and analysis of feature models with [Flamapy](https://www.flamapy.org/). Published in PyPI. |
| [packages/umlfactlabel](packages/umlfactlabel/) | UML Fact Label: metrics and analysis of UML class diagrams. |
| [server](server/) | Flask server and deployment guide. |
| [web/ui](web/ui/) | Web interface shared by all the kinds of models: forms, label, progress and export. |
| [web/fm](web/fm/), [web/uml](web/uml/) | What is specific to the website of each kind of model: texts, icon and packages. They are separate websites. |
| [tests](tests/) | Tests that involve several parts. |
| [docs](docs/) | [How to add metrics and kinds of models](docs/extending.md), images and video. |

## Development
With [uv](https://docs.astral.sh/uv/):

- `uv sync` creates the environment in `.venv`
- `uv run pytest`
- `uv run python server/flask_app.py` opens FM Fact Label in http://127.0.0.1:5000, and `FACTLABEL_KIND=uml uv run python server/flask_app.py` opens UML Fact Label.

With pip, in a virtual environment:

- `pip install -e packages/factlabel -e "packages/fmfactlabel[web]" -e packages/umlfactlabel build pytest`
- `pytest`

### Reference results
The folder `tests/reference` of each package has the complete results of its `tests/models`. If a change in them is intended, generate them again and review the differences:

`uv run python tests/test_reference.py`, or only those of a package with `tests/test_reference.py umlfactlabel`

### Client side (TypeScript)
The compiled version, in [web/ui/static/js](web/ui/static/js/), is also in the repository, so Node is only needed to change it. In the `web/ui` folder:

- `npm install`
- `npm run build`, or `npm run watch` to compile on every change.

### Browser version (Pyodide)
The same website, but the analysis runs in the browser, in a Web Worker, and only a server of static files is needed:

- `uv run python server/website.py fm dist/fm` exports it, or `uml dist/uml`. The folder must not exist.
- `python -m http.server -d dist/fm 8000` to try it in http://127.0.0.1:8000

The packages have the versions of [uv.lock](uv.lock), those of this repository are built from the current code, and those that need WebAssembly are in [web/fm/site.json](web/fm/site.json). To test it in Node with the reference models: `npm install` in `tests/browser` and `node tests/browser/run.mjs dist/fm`.

### Publishing the website
The workflow [Website](.github/workflows/website.yml) exports and tests the browser version on every push. When it is run by hand, the option *publish* chooses a website to publish:

| *publish* | Website | Repository | Secret |
|---|---|---|---|
| `fm` | https://fmfactlabel.github.io/app/ | `fmfactlabel/fmfactlabel.github.io`, only the `app` folder | `FM_WEBSITE_DEPLOY_KEY` |
| `uml` | https://umlfactlabel.github.io/ | `umlfactlabel/umlfactlabel.github.io`, all but its `README.md` | `UML_WEBSITE_DEPLOY_KEY` |

For instance, `gh workflow run website.yml -f publish=uml`. Once per website, before the first time:

1. `ssh-keygen -t ed25519 -N "" -f website_key`
2. In the repository of the website, *Settings > Deploy keys*: add `website_key.pub` with write access.
3. In this repository, *Settings > Secrets and variables > Actions*: add `website_key` as the secret of the table.
4. Remove both files.

### New version of a package
For instance, of `fmfactlabel`:

1. Update the version in `packages/fmfactlabel/pyproject.toml`, and run `uv lock`. Describe the changes in its [changelog](packages/fmfactlabel/CHANGELOG.md).
2. Run the tests.
3. Publish the packages, first `factlabel` if it has changed: `uv build --package fmfactlabel` and `uv publish`.
4. Publish the website.
