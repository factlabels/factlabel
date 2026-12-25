// Runs the analysis in the browser out of the page. See BrowserBackend, that talks to it.
import { PyodideEngine } from './PyodideEngine.js';
let engine;
const send = (event) => globalThis.postMessage(event);
const onProgress = (p, m, d) => send({ type: 'progress', p, m, d: d ?? "" });
globalThis.onmessage = async ({ data }) => {
    try {
        send({ type: 'final', data: await answer(data) });
    }
    catch (error) {
        send({ type: 'error', msg: error.message });
    }
};
async function answer(request) {
    switch (request.method) {
        case 'initialize': {
            const { loadPyodide } = await import(`https://cdn.jsdelivr.net/pyodide/v${request.config.pyodide}/full/pyodide.mjs`);
            engine = new PyodideEngine(request.config, loadPyodide);
            return engine.initialize(onProgress);
        }
        case 'fromFile':
            await write(request.file);
            return engine.fromFile(request.file.name, request.form, request.light, onProgress);
        case 'fromJSON':
            await write(request.file);
            return engine.fromJSON(request.file.name, onProgress);
        case 'fromURL':
            return engine.fromURL(request.url, onProgress);
    }
}
async function write(file) {
    engine.writeFile(file.name, new Uint8Array(await file.arrayBuffer()));
}
