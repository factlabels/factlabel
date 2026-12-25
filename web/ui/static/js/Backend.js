import { readEventStream } from './EventStream.js';
import { PyodideEngine } from './PyodideEngine.js';
export function createBackend(config) {
    return config.browser ? new BrowserBackend(new PyodideEngine(config.browser)) : new ServerBackend();
}
class ServerBackend {
    async initialize() { }
    async fromModel(form, onProgress) {
        return this.post('./', new FormData(form), onProgress);
    }
    async fromJSON(form, onProgress) {
        return this.post('./uploadJSON', new FormData(form), onProgress);
    }
    async fromURL(url, onProgress) {
        return this.post('./fromURL', JSON.stringify({ url }), onProgress, { 'Content-Type': 'application/json' });
    }
    async post(address, body, onProgress, headers = {}) {
        return readEventStream(await fetch(address, { method: 'POST', headers, body }), onProgress);
    }
}
class BrowserBackend {
    engine;
    constructor(engine) {
        this.engine = engine;
    }
    async initialize(onProgress) {
        await this.engine.initialize(onProgress);
    }
    async fromModel(form, onProgress) {
        const file = await this.writeFile(form);
        const fields = {};
        new FormData(form).forEach((value, key) => {
            if (typeof value === "string")
                fields[key] = value;
        });
        return this.engine.fromFile(file, fields, fields["lightFactLabel"] === "on", onProgress);
    }
    async fromJSON(form, onProgress) {
        return this.engine.fromJSON(await this.writeFile(form), onProgress);
    }
    async fromURL(url, onProgress) {
        return this.engine.fromURL(url, onProgress);
    }
    async writeFile(form) {
        const file = form.querySelector('input[type=file]')?.files?.[0];
        if (!file)
            throw new Error("Please, select a file.");
        this.engine.writeFile(file.name, new Uint8Array(await file.arrayBuffer()));
        return file.name;
    }
}
