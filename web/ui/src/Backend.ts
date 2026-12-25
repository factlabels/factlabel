import { readEventStream } from './EventStream.js';
import { PyodideEngine } from './PyodideEngine.js';
import type { FactLabelResult, ProgressCallback, SiteConfig } from './types.js';

/** Who generates the labels. The page does not know whether it is a server or the browser. */
export interface Backend {
    initialize(onProgress: ProgressCallback): Promise<void>;
    fromModel(form: HTMLFormElement, onProgress: ProgressCallback): Promise<FactLabelResult>;
    fromJSON(form: HTMLFormElement, onProgress: ProgressCallback): Promise<FactLabelResult>;
    fromURL(url: string, onProgress: ProgressCallback): Promise<FactLabelResult>;
}

export function createBackend(config: SiteConfig): Backend {
    return config.browser ? new BrowserBackend(new PyodideEngine(config.browser)) : new ServerBackend();
}

class ServerBackend implements Backend {
    async initialize(): Promise<void> {}

    async fromModel(form: HTMLFormElement, onProgress: ProgressCallback): Promise<FactLabelResult> {
        return this.post('./', new FormData(form), onProgress);
    }

    async fromJSON(form: HTMLFormElement, onProgress: ProgressCallback): Promise<FactLabelResult> {
        return this.post('./uploadJSON', new FormData(form), onProgress);
    }

    async fromURL(url: string, onProgress: ProgressCallback): Promise<FactLabelResult> {
        return this.post('./fromURL', JSON.stringify({ url }), onProgress, { 'Content-Type': 'application/json' });
    }

    private async post(address: string, body: BodyInit, onProgress: ProgressCallback, headers: HeadersInit = {}): Promise<FactLabelResult> {
        return readEventStream(await fetch(address, { method: 'POST', headers, body }), onProgress);
    }
}

class BrowserBackend implements Backend {
    constructor(private readonly engine: PyodideEngine) {}

    async initialize(onProgress: ProgressCallback): Promise<void> {
        await this.engine.initialize(onProgress);
    }

    async fromModel(form: HTMLFormElement, onProgress: ProgressCallback): Promise<FactLabelResult> {
        const file = await this.writeFile(form);
        const fields: Record<string, string> = {};
        new FormData(form).forEach((value, key) => {
            if (typeof value === "string") fields[key] = value;
        });
        return this.engine.fromFile(file, fields, fields["lightFactLabel"] === "on", onProgress);
    }

    async fromJSON(form: HTMLFormElement, onProgress: ProgressCallback): Promise<FactLabelResult> {
        return this.engine.fromJSON(await this.writeFile(form), onProgress);
    }

    async fromURL(url: string, onProgress: ProgressCallback): Promise<FactLabelResult> {
        return this.engine.fromURL(url, onProgress);
    }

    private async writeFile(form: HTMLFormElement): Promise<string> {
        const file = form.querySelector<HTMLInputElement>('input[type=file]')?.files?.[0];
        if (!file) throw new Error("Please, select a file.");
        this.engine.writeFile(file.name, new Uint8Array(await file.arrayBuffer()));
        return file.name;
    }
}
