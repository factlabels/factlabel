import { readEventStream } from './EventStream.js';
import type { EngineEvent, EngineRequest, FactLabelResult, ProgressCallback, SiteConfig } from './types.js';

/**
 * Who generates the labels. The page does not know whether it is a server or the browser.
 * The signal cancels the request, that is then rejected.
 */
export interface Backend {
    initialize(onProgress: ProgressCallback): Promise<void>;
    fromModel(form: HTMLFormElement, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult>;
    fromJSON(form: HTMLFormElement, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult>;
    fromURL(url: string, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult>;
}

export function createBackend(config: SiteConfig): Backend {
    return config.browser ? new BrowserBackend(config.browser) : new ServerBackend();
}

/** The server stops the analysis when the connection is closed. */
class ServerBackend implements Backend {
    async initialize(): Promise<void> {}

    async fromModel(form: HTMLFormElement, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult> {
        return this.post('./', new FormData(form), onProgress, signal);
    }

    async fromJSON(form: HTMLFormElement, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult> {
        return this.post('./uploadJSON', new FormData(form), onProgress, signal);
    }

    async fromURL(url: string, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult> {
        return this.post('./fromURL', JSON.stringify({ url }), onProgress, signal, { 'Content-Type': 'application/json' });
    }

    private async post(address: string, body: BodyInit, onProgress: ProgressCallback, signal: AbortSignal, headers: HeadersInit = {}): Promise<FactLabelResult> {
        return readEventStream(await fetch(address, { method: 'POST', headers, body, signal }), onProgress);
    }
}

/**
 * The analysis runs in a worker, not to freeze the page. Nothing can interrupt Python there, so
 * to cancel a request the worker is replaced by another one, that loads Python again meanwhile
 * the user keeps using the page.
 */
class BrowserBackend implements Backend {
    private worker!: Worker;
    private loaded!: Promise<void>;
    private onLoading: ProgressCallback = () => {};

    constructor(private readonly config: SiteConfig['browser'] & {}) {}

    async initialize(onProgress: ProgressCallback): Promise<void> {
        this.onLoading = onProgress;
        this.start();
        await this.loaded;
    }

    async fromModel(form: HTMLFormElement, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult> {
        const file = this.selectedFile(form);
        const fields: Record<string, string> = {};
        new FormData(form).forEach((value, key) => {
            if (typeof value === "string") fields[key] = value;
        });
        return this.request({ method: 'fromFile', file, form: fields, light: fields["lightFactLabel"] === "on" }, onProgress, signal);
    }

    async fromJSON(form: HTMLFormElement, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult> {
        return this.request({ method: 'fromJSON', file: this.selectedFile(form) }, onProgress, signal);
    }

    async fromURL(url: string, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult> {
        return this.request({ method: 'fromURL', url }, onProgress, signal);
    }

    private selectedFile(form: HTMLFormElement): File {
        const file = form.querySelector<HTMLInputElement>('input[type=file]')?.files?.[0];
        if (!file) throw new Error("Please, select a file.");
        return file;
    }

    private start(): void {
        this.worker = new Worker(new URL('./worker.js', import.meta.url), { type: 'module' });
        const wheels = this.config.wheels.map(wheel => new URL(wheel, document.baseURI).href);
        this.loaded = this.ask({ method: 'initialize', config: { ...this.config, wheels } }, (...progress) => this.onLoading(...progress));
        this.loaded.catch(() => {});  // the error is given to the requests
    }

    private async request(request: EngineRequest, onProgress: ProgressCallback, signal: AbortSignal): Promise<FactLabelResult> {
        this.onLoading = onProgress;
        await Promise.race([this.loaded, aborted(signal)]);
        this.onLoading = () => {};
        try {
            return await Promise.race([this.ask(request, onProgress), aborted(signal)]);
        } catch (error) {
            if (signal.aborted) {
                this.worker.terminate();
                this.start();
            }
            throw error;
        }
    }

    /** There is a single request at a time: the page waits for its answer. */
    private ask(request: EngineRequest, onProgress: ProgressCallback): Promise<any> {
        const worker = this.worker;
        return new Promise((resolve, reject) => {
            worker.onerror = event => reject(new Error(event.message || "The application could not be loaded."));
            worker.onmessage = ({ data }: MessageEvent<EngineEvent>) => {
                if (data.type === 'progress') onProgress(data.p, data.m, data.d);
                else if (data.type === 'error') reject(new Error(data.msg));
                else resolve(data.data);
            };
            worker.postMessage(request);
        });
    }
}

function aborted(signal: AbortSignal): Promise<never> {
    return new Promise((_, reject) => {
        if (signal.aborted) reject(signal.reason);
        signal.addEventListener("abort", () => reject(signal.reason), { once: true });
    });
}
