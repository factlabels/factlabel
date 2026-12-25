# factlabel

Generic core of the fact labels of software models. It has no dependencies and knows nothing about any kind of model: [fmfactlabel](../fmfactlabel/) uses it for feature models.

- `ModelKind`: how the models of a kind are read, and their metrics.
- `FactLabel`: the label of a model, from a file, a URL or an object, and its JSON and text.
- `DatasetLabel`: the label of the models of a ZIP file, with the statistics of each property. The models that fail are listed with their error.
- `Service`: what a web application needs, the same for a server and for the browser.

See [how to add metrics and kinds of models](../../docs/extending.md).
