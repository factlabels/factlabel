# Fact Label

Fact labels of software models: a summary of their metrics, similar to the [nutrition facts label](https://en.wikipedia.org/wiki/Nutrition_facts_label).

**All the code is in this repository.** The websites and the packages are generated from it, so nothing is edited anywhere else, except the pages of presentation of FM Fact Label.

- [Command line](#command-line)
- [Where everything is](#where-everything-is)
- [What to do each time](#what-to-do-each-time)
- [Set up, only once](#set-up-only-once)
- [Development](#development)

## Command line
Python 3.11 or later is needed. Each kind of model has its own package and command:

| Models | Install | Command | Formats |
|---|---|---|---|
| Feature models | `pip install fmfactlabel` | `fmfactlabel` | `.uvl`, `.xml` and `.fide` (FeatureIDE), `.gfm.json`, `.json`, `.afm` |
| UML diagrams, the 14 types | `pip install umlfactlabel` | `umlfactlabel` | `.uml` and `.xmi` (UML 2), `.xmi` (Umbrello), `.mdzip` and `.mdxml` (MagicDraw), `.puml`, `.pu`, `.plantuml`, `.mmd`, `.mermaid`, `.yuml` |

The command prints the fact label of a model. The model may be a file, a URL, or a ZIP file with several models to obtain their statistics:
```
fmfactlabel model.uvl
fmfactlabel https://example.org/model.uvl
fmfactlabel models.zip
umlfactlabel shop.puml
```

The options are the same in both commands:

| Option | Description |
|---|---|
| `-o label.json` | Also store the fact label in a JSON file. The *Upload Characterization* tab of the website can show it. |
| `--light` | Only what is quick to compute: the structure and, in feature models, the analysis with SAT and the number of configurations, exact if it is obtained in a moment and estimated otherwise. |
| `--time-limit 300` | Seconds for the analysis of each model, 30 by default, or `none`. It is a maximum: most models take much less. If it is reached, some metrics are missing or estimated. |
| `--name`, `--description`, `--author`, `--year`, `--reference`, `--tags`, `--domain` | Metadata shown in the label. |
| `-h` | Help. |

For instance:
```
fmfactlabel model.uvl --light --name "My model" --author "Jane Doe" -o label.json
```

To run the code of this repository without installing the packages, use [uv](https://docs.astral.sh/uv/) in its folder: `uv run fmfactlabel model.uvl` or `uv run umlfactlabel shop.puml`.

## Where everything is

```
                              ┌─ workflow, publish=fm ──> fmfactlabel.github.io/app/
this repository               ├─ workflow, publish=uml ─> umlfactlabel.github.io/app/
(factlabels/factlabel) ───────┤
                              ├─ uv publish ────────────> PyPI: factlabel, fmfactlabel, umlfactlabel
                              └─ git pull in the server > fmfactlabel.adabyron.uma.es
```

### Folders of this repository
| Folder | Content |
|---|---|
| [packages/factlabel](packages/factlabel/) | Generic core, independent of the kind of model. |
| [packages/fmfactlabel](packages/fmfactlabel/) | FM Fact Label: metrics and analysis of feature models with [Flamapy](https://www.flamapy.org/). Published in PyPI. |
| [packages/umlfactlabel](packages/umlfactlabel/) | UML Fact Label: metrics and analysis of the [14 types of UML diagrams](packages/umlfactlabel/README.md#diagrams). |
| [server](server/) | Flask server and deployment guide. |
| [web/ui](web/ui/) | Web interface shared by all the kinds of models: forms, label, progress and export. |
| [web/fm](web/fm/), [web/uml](web/uml/) | What is specific to the website of each kind of model: texts, icon and packages. They are separate websites. |
| [tests](tests/) | Tests that involve several parts. |
| [docs](docs/) | [How to add metrics and kinds of models](docs/extending.md), images and video. |

### Websites
| Website | What it is | Where it is changed |
|---|---|---|
| https://fmfactlabel.github.io/ | Presentation of FM Fact Label (Jekyll) | By hand, in the repository [fmfactlabel.github.io](https://github.com/fmfactlabel/fmfactlabel.github.io) |
| https://fmfactlabel.github.io/app/ | FM Fact Label, in the browser | Here. The `app` folder of that repository is generated |
| https://umlfactlabel.github.io/ | Presentation of UML Fact Label (Jekyll) | By hand, in the repository [umlfactlabel.github.io](https://github.com/umlfactlabel/umlfactlabel.github.io) |
| https://umlfactlabel.github.io/app/ | UML Fact Label, in the browser | Here. The `app` folder of that repository is generated |
| https://fmfactlabel.adabyron.uma.es/ | FM Fact Label, in our server | Here. See [server/README.md](server/README.md) |

### Organizations of GitHub
- [factlabels](https://github.com/factlabels): the code.
- [fmfactlabel](https://github.com/fmfactlabel) and [umlfactlabel](https://github.com/umlfactlabel): only the website of each application, because its address is the name of the organization. **Do not rename nor delete them**, or the website stops working. Do not create in `fmfactlabel` other repositories called `factlabel`, `fm_characterization` or `umlfactlabel` either: the old links to them are redirected to `factlabels`.

### Previous repositories
They are not used any more: [fm_characterization](https://github.com/factlabels/fm_characterization) is now `packages/fmfactlabel`, `server` and `web`, and the prototype `factlabels/umlfactlabel` is now `packages/umlfactlabel`.

### What to edit
| To change | Edit |
|---|---|
| Metrics of feature models | `packages/fmfactlabel/src/fmfactlabel/fm_metrics.py` or `fm_analysis.py` |
| Metrics of UML diagrams | In `packages/umlfactlabel/src/umlfactlabel`: `uml_metrics.py` (classes), `element_metrics.py` and `link_metrics.py` (the others), and `uml_analysis.py` |
| Appearance or behaviour of both applications | `web/ui` |
| Texts, *About* tab or icon of one application | `web/fm` or `web/uml` |
| Another kind of model | [docs/extending.md](docs/extending.md) |

## What to do each time
The commands are run in the folder of this repository.

### 1. Change something
```
git switch main
git pull
uv sync
```
Make the change, and try it in http://127.0.0.1:5000:
```
uv run python server/flask_app.py
env FACTLABEL_KIND=uml uv run python server/flask_app.py
```
If the change is in the TypeScript of `web/ui`, compile it before: `npm run build --prefix web/ui`.

### 2. Test it and push it
```
uv run pytest
git add -A
git commit -m "Describe the change"
git push
gh run list
```
If the results of the metrics change on purpose, see [Reference results](#reference-results). Nothing is published yet: pushing only runs the tests.

### 3. Publish the websites
When both workflows of the last push pass, publish the website that has changed, or both:
```
gh workflow run website.yml -f publish=fm
gh workflow run website.yml -f publish=uml
gh run list --workflow website.yml
```
It takes a few minutes. The websites do not need the packages of PyPI.

### 4. Publish the packages in PyPI
Only so that others can install the new version with pip. For instance, for `fmfactlabel`:

1. Increase `version` in `packages/fmfactlabel/pyproject.toml`: PyPI never accepts the same version twice. Describe the changes in its `CHANGELOG.md`.
2. Run `uv lock`, and repeat step 2.
3. Build it and publish it. If `factlabel` has also changed, publish it first, because the others need it.

```
uv build --package fmfactlabel -o dist/pypi
uv publish dist/pypi/fmfactlabel-2.0.0*
```
With the new version instead of 2.0.0. It asks for a user, `__token__`, and a password, the [token of PyPI](https://pypi.org/manage/account/token/), with its prefix `pypi-`. The first version of a new package needs a token whose scope is *Entire account*.

### 5. Update our server
In the server, as explained in [server/README.md](server/README.md#update).

## Set up, only once
### Tools
[uv](https://docs.astral.sh/uv/), [GitHub CLI](https://cli.github.com/) and, only to change the TypeScript, Node. Then:
```
gh auth login -h github.com -p https -w -s workflow
gh auth setup-git
gh repo set-default factlabels/factlabel
npm ci --prefix web/ui
```

### Permission to publish a website
The workflow writes in the repository of the website with a deploy key, that is stored as a secret of this repository:

| Website | Repository | Secret |
|---|---|---|
| `fm` | `fmfactlabel/fmfactlabel.github.io` | `FM_WEBSITE_DEPLOY_KEY` |
| `uml` | `umlfactlabel/umlfactlabel.github.io` | `UML_WEBSITE_DEPLOY_KEY` |

1. In the organization of the website, *Settings > Member privileges > Deploy keys*: *Enabled*.
2. For instance, for `fm`:

```
ssh-keygen -t ed25519 -N "" -C "factlabel workflow" -f ~/fm_website_key
gh repo deploy-key add ~/fm_website_key.pub -R fmfactlabel/fmfactlabel.github.io --allow-write --title "factlabel workflow"
gh secret set FM_WEBSITE_DEPLOY_KEY -R factlabels/factlabel < ~/fm_website_key
rm ~/fm_website_key ~/fm_website_key.pub
```
If the access of GitHub CLI is revoked, GitHub also removes the key, and this has to be repeated.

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
