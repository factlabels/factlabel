import type { LabelData } from './FactLabelChart.js';

/** What the Python service answers (see service.py), in the server and in the browser. */
export interface FactLabelResult {
    name: string;
    label: LabelData;
    text: string;
}

export type ProgressCallback = (percent: number, message: string, detail?: string) => void;

/** What the server (see stream() in flask_app.py) or the worker say about a request. */
export type EngineEvent =
    | { type: 'progress'; p: number; m: string; d: string }
    | { type: 'final'; data: any }
    | { type: 'error'; msg: string };

/** What the worker is asked for. */
export type EngineRequest =
    | { method: 'initialize'; config: BrowserConfig }
    | { method: 'fromFile'; file: File; form: Record<string, string>; light: boolean }
    | { method: 'fromJSON'; file: File }
    | { method: 'fromURL'; url: string };

/** The configuration that website.py writes in the page. */
export interface SiteConfig {
    title: string;
    version: string;
    rules_before: string[];
    time_limit: number;             // seconds, that by default
    browser: BrowserConfig | null;  // null: the analysis runs in the server
}

export interface BrowserConfig {
    pyodide: string;             // version
    pyodide_packages: string[];  // those that Pyodide has
    wheels: string[];            // addresses, relative to the page, in the order of installation
    service: string;             // Python package of the kind of model
}
