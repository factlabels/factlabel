import { readEventStream } from './EventStream.js';
export function createBackend(config) {
    return config.browser ? new BrowserBackend(config.browser) : new ServerBackend();
}
/** The server stops the analysis when the connection is closed. */
class ServerBackend {
    async initialize() { }
    async fromModel(form, onProgress, signal) {
        return this.post('./', new FormData(form), onProgress, signal);
    }
    async fromJSON(form, onProgress, signal) {
        return this.post('./uploadJSON', new FormData(form), onProgress, signal);
    }
    async fromURL(url, onProgress, signal) {
        return this.post('./fromURL', JSON.stringify({ url }), onProgress, signal, { 'Content-Type': 'application/json' });
    }
    async post(address, body, onProgress, signal, headers = {}) {
        return readEventStream(await fetch(address, { method: 'POST', headers, body, signal }), onProgress);
    }
}
/**
 * The analysis runs in a worker, not to freeze the page. Nothing can interrupt Python there, so
 * to cancel a request the worker is replaced by another one, that loads Python again meanwhile
 * the user keeps using the page.
 */
class BrowserBackend {
    config;
    worker;
    loaded;
    onLoading = () => { };
    constructor(config) {
        this.config = config;
    }
    async initialize(onProgress) {
        this.onLoading = onProgress;
        this.start();
        await this.loaded;
    }
    async fromModel(form, onProgress, signal) {
        const file = this.selectedFile(form);
        const fields = {};
        new FormData(form).forEach((value, key) => {
            if (typeof value === "string")
                fields[key] = value;
        });
        return this.request({ method: 'fromFile', file, form: fields, light: fields["lightFactLabel"] === "on" }, onProgress, signal);
    }
    async fromJSON(form, onProgress, signal) {
        return this.request({ method: 'fromJSON', file: this.selectedFile(form) }, onProgress, signal);
    }
    async fromURL(url, onProgress, signal) {
        return this.request({ method: 'fromURL', url }, onProgress, signal);
    }
    selectedFile(form) {
        const file = form.querySelector('input[type=file]')?.files?.[0];
        if (!file)
            throw new Error("Please, select a file.");
        return file;
    }
    start() {
        this.worker = new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
        const wheels = this.config.wheels.map(wheel => new URL(wheel, document.baseURI).href);
        this.loaded = this.ask({ method: 'initialize', config: { ...this.config, wheels } }, (...progress) => this.onLoading(...progress));
        this.loaded.catch(() => { }); // the error is given to the requests
    }
    async request(request, onProgress, signal) {
        this.onLoading = onProgress;
        await Promise.race([this.loaded, aborted(signal)]);
        this.onLoading = () => { };
        try {
            return await Promise.race([this.ask(request, onProgress), aborted(signal)]);
        }
        catch (error) {
            if (signal.aborted) {
                this.worker.terminate();
                this.start();
            }
            throw error;
        }
    }
    /** There is a single request at a time: the page waits for its answer. */
    ask(request, onProgress) {
        const worker = this.worker;
        return new Promise((resolve, reject) => {
            worker.onerror = event => reject(new Error(event.message || "The application could not be loaded."));
            worker.onmessage = ({ data }) => {
                if (data.type === 'progress')
                    onProgress(data.p, data.m, data.d);
                else if (data.type === 'error')
                    reject(new Error(data.msg));
                else
                    resolve(data.data);
            };
            worker.postMessage(request);
        });
    }
}
function aborted(signal) {
    return new Promise((_, reject) => {
        if (signal.aborted)
            reject(signal.reason);
        signal.addEventListener("abort", () => reject(signal.reason), { once: true });
    });
}
