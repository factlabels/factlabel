import type { LabelData } from './FactLabelChart.js';

/** What the Python service answers (see service.py), in the server and in the browser. */
export interface FactLabelResult {
    name: string;
    label: LabelData;
    text: string;
}

export type ProgressCallback = (percent: number, message: string, detail?: string) => void;

/** The configuration that website.py writes in the page. */
export interface SiteConfig {
    title: string;
    version: string;
    rules_before: string[];
    browser: BrowserConfig | null;  // null: the analysis runs in the server
}

export interface BrowserConfig {
    pyodide: string;             // version
    pyodide_packages: string[];  // those that Pyodide has
    wheels: string[];            // addresses, in the order of installation
    service: string;             // Python package of the kind of model
}
