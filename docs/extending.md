# Adding metrics and kinds of models

The core ([packages/factlabel](../packages/factlabel/)) knows nothing about any kind of model. Each kind is a package that declares how its models are read and which metrics they have. Everything else is shared: the label, its JSON and text, the statistics of several models, the command line, the server and the progress.

```
fmfactlabel ─┐
umlfactlabel ┼─> factlabel        server ─> the kind that it serves
...         ─┘
```

A kind never uses another one, and the core uses none ([a test](../tests/test_architecture.py) checks it).

## Adding a metric
Write a function that returns its value, with its texts next to it. For example, in [fm_metrics.py](../packages/fmfactlabel/src/fmfactlabel/fm_metrics.py):

```python
@feature_models.metric(
    'Features with long names',
    'Features whose name has more than 30 characters.',
    parent=features, needs=[structure])
def features_with_long_names(s: Structure) -> list[str]:
    return [f.name for f in s.features if len(f.name) > 30]
```

- Use `metric` for the structure of the model, `analysis` for its semantics, and `metadata` for the data about the model.
- The label shows the metrics in the order of the code. `parent` is the metric under which it is shown.
- **Value:** a list, a number, a `bool`, a text or `None`. Do not format nor round it: use `Count` for numbers that may be huge or estimated, and `Percentage` for shares.
- **Ratio:** a list has the ratio over its parent, when the parent is also a list. If the whole is another metric, say it with `ratio_of`.
- **`light`:** the light label has all the metrics, but of `analysis` only those with `light=True`. Use it for what is quick: when `context.light`, their resources must avoid what may take long, and return an estimation or `UNAVAILABLE`.
- **`needs`:** what the function receives. By default, the model.

Then generate the reference results again and review the differences (see the [README](../README.md)). The web needs no change.

## Sharing an expensive computation
A resource is computed once per label, only if some metric needs it. See [fm_solvers.py](../packages/fmfactlabel/src/fmfactlabel/fm_solvers.py):

```python
@feature_models.resource
async def bdd(context: Context) -> Any:
    answers = await context.get(sat)        # another resource
    if not answers.valid:
        return UNAVAILABLE                  # its metrics are left out of the label
    await context.report(50, 'BDD analysis')  # before starting, for the progress bar
    ...
```

The percentages go from 40 to 95 in `analysis`. What may take long has to run with `run_limited`: in a process with a time limit, that is also stopped when the user cancels. The time limit is that of the whole analysis (`context.time_left`). It returns `UNAVAILABLE` if there is no result, and `context.out_of_time` tells the user why something is missing. Several can run at the same time with `asyncio.gather`, as those of Z3 do.

## Datasets
There is nothing to do: the label of a ZIP file has the statistics of every property whose values are numbers, lists, yes or no, `Count` or `Percentage`, and how many models have each text of the metadata. See [dataset.py](../packages/factlabel/src/factlabel/dataset.py).

## Adding a kind of model
1. Create `packages/<name>` with its `pyproject.toml`, that depends on `factlabel`.
2. Declare the kind, its metrics, its label and its service:

   ```python
   petri_nets = ModelKind('Petri net', {'.pnml': read_pnml})

   @petri_nets.metric('Places', 'Places of the net.')
   def places(net):
       return [place.name for place in net.places]

   class PetriNetLabel(FactLabel):
       kind = petri_nets

   service = Service(PetriNetLabel)
   ```

3. Its website: `web/<name>` with its `site.json`, its `about.html` and its icon, as [web/uml](../web/uml/). `FACTLABEL_KIND=<name> python server/flask_app.py` opens it. The forms, the label, the progress and the export are in [web/ui](../web/ui/), shared by all.

4. Its reference results: put some models in `packages/<name>/tests/models` and run `python tests/test_reference.py <name>`. They are also compared in the browser version.
5. Add it to the `pyproject.toml` of the repository and to the [workflows](../.github/workflows/).

[packages/umlfactlabel](../packages/umlfactlabel/) is an example without dependencies. [The tests of the core](../packages/factlabel/tests/test_core.py) have a complete kind in a few lines.

## JSON
`schema` is the version of the format and `kind` the kind of model. The labels saved by the versions without them can still be opened. The label of a dataset has the same sections, with a text as `value`, the rows of its dialog in `summary` and the numbers in `stats`; and `dataset` has its models and those that failed. Increase `SCHEMA_VERSION` if a change prevents the previous readers from using the file.
