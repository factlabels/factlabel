# Fact Label

Fact labels of software models: a summary of their metrics, similar to the [nutrition facts label](https://en.wikipedia.org/wiki/Nutrition_facts_label).

| Folder | Content |
|---|---|
| [packages/factlabel](packages/factlabel/) | Generic core, independent of the kind of model. |
| [packages/fmfactlabel](packages/fmfactlabel/) | FM Fact Label: metrics and analysis of feature models with [Flamapy](https://www.flamapy.org/). Published in PyPI. |
| [server](server/) | Flask server and deployment guide. |
| [web/ui](web/ui/) | Web interface shared by all the kinds of models: forms, label, progress and export. |
| [web/fm](web/fm/) | What is specific to the website of FM Fact Label: texts, icon and packages. |
| [tests](tests/) | Tests that involve several parts. |
| [docs](docs/) | [How to add metrics and kinds of models](docs/extending.md), images and video. |

## Development
With [uv](https://docs.astral.sh/uv/):

- `uv sync` creates the environment in `.venv`
- `uv run pytest`
- `uv run python server/flask_app.py` opens FM Fact Label in http://127.0.0.1:5000

With pip, in a virtual environment:

- `pip install -e packages/factlabel -e "packages/fmfactlabel[web]" build pytest`
- `pytest`

### Reference results
[packages/fmfactlabel/tests/reference](packages/fmfactlabel/tests/reference/) has the complete results of the test models. If a change in them is intended, generate them again and review the differences:

`uv run python packages/fmfactlabel/tests/test_reference.py`

### Client side (TypeScript)
The compiled version, in [web/ui/static/js](web/ui/static/js/), is also in the repository, so Node is only needed to change it. In the `web/ui` folder:

- `npm install`
- `npm run build`, or `npm run watch` to compile on every change.

### Browser version (Pyodide)
The same website, but the analysis runs in the browser, in a Web Worker, and only a server of static files is needed:

- `uv run python server/website.py fm dist/fm` exports it. The folder must not exist.
- `python -m http.server -d dist/fm 8000` to try it in http://127.0.0.1:8000

The packages have the versions of [uv.lock](uv.lock), those of this repository are built from the current code, and those that need WebAssembly are in [web/fm/site.json](web/fm/site.json). To test it in Node with the reference models: `npm install` in `tests/browser` and `node tests/browser/run.mjs dist/fm`.

### Publishing the website
The workflow [Website](.github/workflows/website.yml) exports and tests the browser version on every push. It only publishes it, in the `app` folder of [fmfactlabel.github.io](https://github.com/fmfactlabel/fmfactlabel.github.io), when it is run by hand with the option *publish*. Once, before the first time:

1. `ssh-keygen -t ed25519 -N "" -f website_key`
2. In fmfactlabel.github.io, *Settings > Deploy keys*: add `website_key.pub` with write access.
3. In this repository, *Settings > Secrets and variables > Actions*: add `website_key` as `WEBSITE_DEPLOY_KEY`.
4. Remove both files.

### New version of FM Fact Label
1. Update the version in `packages/fmfactlabel/pyproject.toml`, and run `uv lock`. Describe the changes in its [changelog](packages/fmfactlabel/CHANGELOG.md).
2. Run the tests.
3. Publish the packages, first `factlabel` if it has changed: `uv build --package fmfactlabel` and `uv publish`.
4. Publish the website.
