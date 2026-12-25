// The request arrives in the global `request`, never inside the code: the names and the metadata
// that the user writes may have quotes or anything else.
const RUN = (service, call) => `
import json
import js
from ${service} import service

def on_progress(percentage, message, detail=""):
    js.py_progress_callback(percentage, message, detail)

_request = json.loads(request)
try:
    _answer = {"result": ${call}}
except Exception as error:  # the user needs its message, not the traceback of Pyodide
    _answer = {"error": str(error)}
json.dumps(_answer, ensure_ascii=False)
`;
/** Runs the Python service of a kind of model in the browser. It needs nothing of the page. */
export class PyodideEngine {
    config;
    loadPyodide;
    instance = null;
    constructor(config, loadPyodide) {
        this.config = config;
        this.loadPyodide = loadPyodide;
    }
    async initialize(onProgress) {
        onProgress(5, "Loading Python...");
        const instance = await this.loadPyodide();
        onProgress(15, "Preparing environment...");
        await instance.loadPackage(["micropip", ...this.config.pyodide_packages]);
        for (const [i, wheel] of this.config.wheels.entries()) {
            const name = wheel.split('/').pop().split('-').slice(0, 2).join(' ');
            onProgress(15 + 80 * i / this.config.wheels.length, "Installing dependencies...", `(${i + 1}/${this.config.wheels.length}) ${name}`);
            instance.globals.set("wheel_url", wheel);
            try {
                // Without dependencies: the list is complete, and some only exist for servers.
                await instance.runPythonAsync("import micropip\nawait micropip.install(wheel_url, deps=False)");
            }
            catch (error) {
                throw new Error(`Failed to install ${name}: ${error.message}`);
            }
        }
        onProgress(95, "Starting...");
        await instance.runPythonAsync(`import ${this.config.service}`);
        this.instance = instance;
    }
    writeFile(name, data) {
        this.ready().FS.writeFile(name, data);
    }
    /** The label of a file already written with writeFile. */
    async fromFile(file, form, light, onProgress) {
        return this.run(`await service.characterize_file(_request["file"], _request["form"], _request["light"], on_progress)`, { file, form, light }, onProgress);
    }
    /** A label that was saved as JSON. */
    async fromJSON(file, onProgress) {
        return this.run(`service.load_characterization(json.load(open(_request["file"], encoding="utf-8")))`, { file }, onProgress);
    }
    /** The label of the file in a URL, downloaded by the browser. */
    async fromURL(url, onProgress) {
        await this.ready().runPythonAsync("import pyodide_http\npyodide_http.patch_all()  # urllib uses the fetch of the browser");
        return this.run(`await service.characterize_url(_request["url"], on_progress)`, { url }, onProgress);
    }
    ready() {
        if (!this.instance)
            throw new Error("The application is still loading. Try again in a few seconds.");
        return this.instance;
    }
    async run(call, request, onProgress) {
        const instance = this.ready();
        globalThis.py_progress_callback = onProgress;
        instance.globals.set("request", JSON.stringify(request));
        const answer = JSON.parse(await instance.runPythonAsync(RUN(this.config.service, call)));
        if (answer.error !== undefined)
            throw new Error(answer.error);
        return answer.result;
    }
}
