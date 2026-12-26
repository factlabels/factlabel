# Table of Contents
- [Table of Contents](#table-of-contents)
- [FM Fact Label: A Configurable and Interactive Visualization of Feature Model Characterizations](#fm-fact-label-a-configurable-and-interactive-visualization-of-feature-model-characterizations)
  - [Available online](#available-online)
  - [Artifact description](#artifact-description)
  - [How to use it](#how-to-use-it)
  - [Deployment of the web application locally](#deployment-of-the-web-application-locally)
    - [Requirements](#requirements)
    - [Download and install](#download-and-install)
    - [Execution](#execution)
  - [Video](#video)
  - [Architecture and repository's structure and contents](#architecture-and-repositorys-structure-and-contents)
    - [Software architecture](#software-architecture)
    - [Repository's structure and contents](#repositorys-structure-and-contents)
  - [Development](#development)
  - [References and third-party software](#references-and-third-party-software)

# FM Fact Label: A Configurable and Interactive Visualization of Feature Model Characterizations
A tool to generate visualizations of feature model characterizations as a fact label similar to the [nutritions fact label](https://en.wikipedia.org/wiki/Nutrition_facts_label).

## Available online
- [FM Fact Label](https://fmfactlabel.adabyron.uma.es/)


## Artifact description
*FM Fact Label* is an online web-based application that builds an FM characterization and generates its visualization as a fact label.

It offers a web service providing an online form to upload the FM and its metadata. The form has two tabs: one to upload a UVL model, or a ZIP file with several to obtain their statistics, and another to upload the JSON file of a characterization already generated, only to show its fact label. The Python package and the command line also read the FeatureIDE, JSON and AFM formats.
At this date, the FM characterization provides up to 79 measures, including metrics and analysis results, and it is open to extension with further metrics from the SPL literature.
The fact label visualization is automatically generated using [D3](https://d3js.org/). D3 relies on web standards (HTML, CSS, JavaScript, SVG, and JSON) to combine visualization components and a data-driven approach that allows binding arbitrary data to a Document Object Model (DOM), and then applying data-driven transformations to the DOM. The tool benefits from D3 to provide an interactive and configurable visualization of the FM characterization.

## How to use it
The tool is currently deployed and available online in the following link: 

https://fmfactlabel.adabyron.uma.es/

The main use case of the tool is uploading an FM and automatically generates a visualization of its characterization which can be customized and exported. The use case can be described with the following steps:
- Upload an FM and provide metadata.
- Build the FM characterization and generate the FM fact label.
- Interact with the FM fact label.
- Customize the FM fact label.
- Export the FM fact label and the FM characterization.

<video width="320" height="240" controls>
  <source src="../../docs/fm/video_demo.mp4" type="video/mp4">
</video>



## Deployment of the web application locally

### Requirements
- [Python 3.11+](https://www.python.org/)
- [Flask](https://flask.palletsprojects.com/en/3.0.x/)
- [Flamapy](https://www.flamapy.org/)
- [D3.js](https://d3js.org/)

### Download and install
1. Install [Python 3.11+](https://www.python.org/)
2. Clone this repository and enter into the main directory:

    `git clone https://github.com/factlabels/factlabel`

    `cd factlabel` 
3. Create a virtual environment: 
   
   `python -m venv env`
4. Activate the environment: 
   
   In Linux: `source env/bin/activate`

   In Windows: `.\env\Scripts\Activate`
   
5. Install the dependencies: 
   
   `pip install -e packages/factlabel -e "packages/fmfactlabel[web]"`

   

### Execution
To run the server locally execute the following command:

   `python server/flask_app.py`

Access to the web service in the localhost:

http://127.0.0.1:5000

The server is configured with environment variables:

| Variable | Default | Description |
|---|---|---|
| `HOST` | `127.0.0.1` | `0.0.0.0` makes the server reachable from other machines. |
| `PORT` | `5000` | Port of the server. |
| `FLASK_DEBUG` | | `1` enables the debugger, only for the local machine. |

In production use gunicorn: see [deployment](../../server/README.md).

### Command line
Install it with `pip install fmfactlabel`. Then, `fmfactlabel model.uvl` prints the fact label. Use `-o label.json` to store it, `--light` to only obtain what is quick to compute (the structure, the analysis with SAT and the number of configurations, maybe estimated), `--time-limit 300` to give 300 seconds to the analysis of each model instead of 30 (or `none`), and `-h` to see the other options. The model may also be a URL, or a ZIP file to obtain the statistics of its models.

## Video

https://user-images.githubusercontent.com/1789503/172726157-11ebe212-41f6-47a1-9ab7-ee378ed1aab7.mp4


## Architecture and repository's structure and contents
Here is a description of the architecture of the tool and the folders' structure and contents of this repository for those interesting in contributing to the project.

### Software architecture

![Software architecture](../../docs/fm/architecture.png "Software architecture")

The tool offers a web service to upload the feature model and its metadata via an online form. The analysis is delegated to [Flamapy](https://www.flamapy.org/), that uses SAT, BDD and Z3. The figure is about the first version: now each metric is declared as a function, and the generic part is in the package [factlabel](../factlabel/). See [how to add metrics](../../docs/extending.md).

### Repository's structure and contents
- [src/fmfactlabel](src/fmfactlabel/): the metrics of the feature models.
  - `fm_metadata.py`, `fm_metrics.py` and `fm_analysis.py` declare them, in the order of the label.
  - `fm_structure.py` traverses the model and `fm_solvers.py` calls the solvers, once for all the metrics.
  - `fm_reader.py` reads the formats.
- [tests](tests/): the tests, with the feature models that they use and their reference results.
- [web/ui](../../web/ui/): the client side. [FactLabelChart.ts](../../web/ui/src/FactLabelChart.ts) builds the visualization with [D3.js](https://d3js.org/). What is specific to this application is in [web/fm](../../web/fm/).
- [server/flask_app.py](../../server/flask_app.py): the [Flask](https://flask.palletsprojects.com/) server.
- [docs/fm](../../docs/fm/): the images and videos of this file.

## Development
See the [README](../../README.md) of the repository.

## References and third-party software
- [D3: Data-Driven Documents](https://d3js.org/)
- [Flama](https://www.flamapy.org/)
- [Flask](https://flask.palletsprojects.com/en/3.0.x/)
