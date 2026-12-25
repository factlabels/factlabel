# Fact Label

Fact labels of software models: a summary of their metrics, similar to the [nutrition facts label](https://en.wikipedia.org/wiki/Nutrition_facts_label).

| Folder | Content |
|---|---|
| [packages/factlabel](packages/factlabel/) | Generic core, independent of the kind of model. |
| [packages/fmfactlabel](packages/fmfactlabel/) | FM Fact Label: metrics and analysis of feature models with [Flamapy](https://www.flamapy.org/). Published in PyPI. |
| [server](server/) | Flask server and deployment guide. |
| [web/fm](web/fm/) | Web application of FM Fact Label, for the server and for the browser alone (Pyodide). |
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
The compiled version, in [web/fm/static/js](web/fm/static/js/), is also in the repository. In the `web/fm` folder:

- `npm install`
- `npm run build`, or `npm run watch` to compile on every change.

### Browser version (Pyodide)
With `"is_flask": false` in [web/fm/config.json](web/fm/config.json), the `web/fm` folder is a static website that runs the analysis in the browser with the wheels of [web/fm/flamapy](web/fm/flamapy/). After changing the code of `factlabel` or `fmfactlabel`, build its wheel again (the tests check it):

`uv run python -m build --wheel --outdir web/fm/flamapy packages/fmfactlabel`

### New version of FM Fact Label
1. Update the version in `packages/fmfactlabel/pyproject.toml` and, in `web/fm`, in `config.json`, `package.json` and `src/PyodideEngine.ts`. Describe the changes in its [changelog](packages/fmfactlabel/CHANGELOG.md).
2. Remove the old wheel, build the new one and compile the client side.
3. Publish the packages, first `factlabel` if it has changed: `uv build --package fmfactlabel` and `uv publish`.
