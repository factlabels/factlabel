import { createBackend } from './Backend.js';
import { FactLabelChart } from './FactLabelChart.js';
import { ProgressBar } from './ProgressBar.js';
import type { FactLabelResult, ProgressCallback, SiteConfig } from './types.js';

// The modules run when the page is complete, so every element exists.
const config: SiteConfig = JSON.parse(document.getElementById("config")!.textContent!);
const backend = createBackend(config);
const progress = new ProgressBar(null, { isModal: true, title: "Generating Fact Label", color: "#007bff" });

setupForm("modelForm", "Analysis completed!", (form, onProgress) => backend.fromModel(form, onProgress));
setupForm("jsonForm", "Characterization reconstructed!", (form, onProgress) => backend.fromJSON(form, onProgress));
setupCopyButtons();
setupYears();
start();

async function start(): Promise<void> {
    if (config.browser && !await initialize()) return;
    const url = new URLSearchParams(window.location.search).get('file');
    if (url) await generate("Analysis completed!", onProgress => backend.fromURL(url, onProgress));
}

async function initialize(): Promise<boolean> {
    const loader = new ProgressBar("progress-anchor", { isModal: false, title: `Initializing ${config.title}`, color: "#000000" });
    loader.show();
    try {
        await backend.initialize((p, msg, detail) => loader.update(p, msg, detail ?? ""));
        loader.setState("success");
        loader.update(100, `${config.title} Ready!`, "");
        loader.hide(1500);
        return true;
    } catch (error: any) {
        console.error("Error initializing the application:", error);
        loader.setState("error");
        loader.update(100, "Error", error.message);
        return false;
    }
}

function setupForm(id: string, doneMessage: string, request: (form: HTMLFormElement, onProgress: ProgressCallback) => Promise<FactLabelResult>): void {
    const form = document.getElementById(id) as HTMLFormElement;
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const button = form.querySelector<HTMLButtonElement>("button[type=submit]")!;
        button.disabled = true;
        await generate(doneMessage, onProgress => request(form, onProgress));
        button.disabled = false;
    });
}

/** Runs a request showing its progress, and its result or its error. */
async function generate(doneMessage: string, request: (onProgress: ProgressCallback) => Promise<FactLabelResult>): Promise<void> {
    progress.show();
    progress.setState("loading");
    progress.update(0, "Preparing request...", "");
    try {
        showLabel(await request((p, msg, detail) => progress.update(p, msg, detail ?? "")));
        progress.update(100, "Fact Label generated!", doneMessage);
        progress.setState("success");
        progress.hide(1500);
    } catch (error: any) {
        console.error("Error generating the fact label:", error);
        progress.setState("error");
        progress.update(100, "Error", error.message);
        progress.hide(5000);
    }
}

function showLabel(result: FactLabelResult): void {
    document.getElementById("exportDropdown")!.classList.remove("d-none");
    document.getElementById("optionsPanel")!.classList.remove("d-none");
    const container = document.getElementById("factLabelChart")!;
    container.replaceChildren();
    const chart = new FactLabelChart("#factLabelChart", result, {
        zeroValuesSelector: "#collapseZeroValues",
        subPropertiesSelector: "#collapseSubProperties",
        zebraStripingSelector: "#checkZebraStriping",
        showRatioBarSelector: "#checkRatioBar",
        showPercentagesSelector: "#checkShowPercentages",
        metricsSelectorContainer: "#metricsSelectorContainer",
        rulesBefore: config.rules_before,
    });
    container.dataset.model = result.name;
    onExport("saveSVG", () => chart.export("svg"));
    onExport("savePNG", () => chart.export("png"));
    onExport("savePDF", () => chart.export("pdf"));
    onExport("saveJSON", () => chart.downloadSource("json"));
    onExport("saveTXT", () => chart.downloadSource("txt"));
}

function onExport(id: string, save: () => void): void {
    document.getElementById(id)!.onclick = (event) => {  // replaces that of the previous label
        event.preventDefault();
        save();
    };
}

/** <button data-copy="#id"> copies the text of that element. */
function setupCopyButtons(): void {
    document.querySelectorAll<HTMLElement>("[data-copy]").forEach(button => {
        button.addEventListener("click", async () => {
            await navigator.clipboard.writeText(document.querySelector(button.dataset.copy!)!.textContent!);
            const content = button.innerHTML;
            button.textContent = "Copied!";
            setTimeout(() => { button.innerHTML = content; }, 1500);
        });
    });
}

function setupYears(): void {
    const year = new Date().getFullYear();
    document.getElementById("current-year")!.textContent = String(year);
    (document.getElementById("inputYear") as HTMLInputElement).max = String(year + 1);
}
