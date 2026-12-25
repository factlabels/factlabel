import { createBackend } from './Backend.js';
import { FactLabelChart } from './FactLabelChart.js';
import { ProgressBar } from './ProgressBar.js';
import type { FactLabelResult, ProgressCallback, SiteConfig } from './types.js';

// The modules run when the page is complete, so every element exists.
const config: SiteConfig = JSON.parse(document.getElementById("config")!.textContent!);
const backend = createBackend(config);
// Seconds without news after which the light label is suggested.
const LONG_SILENCE = 20;
const progress = new ProgressBar(null, { isModal: true, title: "Generating Fact Label", color: "#007bff" });

setupForm("modelForm", "Analysis completed!", (form, onProgress, signal) => backend.fromModel(form, onProgress, signal));
setupForm("jsonForm", "Characterization reconstructed!", (form, onProgress, signal) => backend.fromJSON(form, onProgress, signal));
setupCopyButtons();
setupYears();
setupTimeLimit();
start();

async function start(): Promise<void> {
    if (config.browser && !await initialize()) return;
    const url = new URLSearchParams(window.location.search).get('file');
    if (url) await generate("Analysis completed!", (onProgress, signal) => backend.fromURL(url, onProgress, signal));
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

function setupForm(id: string, doneMessage: string, request: (form: HTMLFormElement, onProgress: ProgressCallback, signal: AbortSignal) => Promise<FactLabelResult>): void {
    const form = document.getElementById(id) as HTMLFormElement;
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const button = form.querySelector<HTMLButtonElement>("button[type=submit]")!;
        button.disabled = true;
        await generate(doneMessage, (onProgress, signal) => request(form, onProgress, signal));
        button.disabled = false;
    });
}

/** Runs a request showing its progress, and its result or its error. The user may cancel it. */
async function generate(doneMessage: string, request: (onProgress: ProgressCallback, signal: AbortSignal) => Promise<FactLabelResult>): Promise<void> {
    const controller = new AbortController();
    let silence: number | undefined;
    // The server always has news, but the browser may not have any for minutes.
    const waitForNews = () => {
        window.clearTimeout(silence);
        silence = window.setTimeout(() => progress.update(undefined, undefined, "This is taking long. You can cancel it and generate the light fact label."), LONG_SILENCE * 1000);
    };
    progress.show();
    progress.setState("loading");
    progress.setButton("Cancel", () => controller.abort());
    progress.update(0, "Preparing request...", "");
    try {
        showLabel(await request((p, msg, detail) => {
            progress.update(p, msg, detail ?? "");
            waitForNews();
        }, controller.signal));
        progress.setButton();
        progress.update(100, "Fact Label generated!", doneMessage);
        progress.setState("success");
        progress.hide(1500);
    } catch (error: any) {
        if (controller.signal.aborted) return progress.hide();
        console.error("Error generating the fact label:", error);
        progress.setState("error");
        progress.update(100, "Error", error.message);
        progress.setButton("Close", () => progress.hide());
    } finally {
        window.clearTimeout(silence);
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
    document.getElementById("outOfTime")!.classList.toggle("d-none", !result.label.out_of_time);
    showUnread(result.label.dataset?.failures ?? {});
    onExport("saveSVG", () => chart.export("svg"));
    onExport("savePNG", () => chart.export("png"));
    onExport("savePDF", () => chart.export("pdf"));
    onExport("saveJSON", () => chart.downloadSource("json"));
    onExport("saveTXT", () => chart.downloadSource("txt"));
}

/** The models of a dataset that are not in its label, and why. */
function showUnread(failures: Record<string, string>): void {
    const models = Object.entries(failures);
    const unread = document.getElementById("unreadModels")!;
    unread.classList.toggle("d-none", !models.length);
    unread.querySelector("summary")!.textContent = `Models that could not be read (${models.length})`;
    unread.querySelector("ul")!.replaceChildren(...models.map(([model, error]) => {
        const item = document.createElement("li");
        item.append(Object.assign(document.createElement("strong"), { textContent: model }), `: ${error}`);
        return item;
    }));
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

/** The menu with the time limit, whose button shows the chosen one. */
function setupTimeLimit(): void {
    const menu = document.getElementById("timeLimitMenu")!;
    const minutes = document.getElementById("inputMinutes") as HTMLInputElement;
    const update = () => {
        // A wrong number would be rejected by the form without showing why: the menu is closed.
        minutes.value = String(Math.max(1, Math.round(Number(minutes.value)) || 1));
        const chosen = menu.querySelector<HTMLInputElement>("input[type=radio]:checked")!.value;
        document.getElementById("timeLimitText")!.textContent = chosen === "none" ? "none"
            : chosen === "default" ? `${config.time_limit} seconds`
            : `${minutes.value} ${minutes.value === "1" ? "minute" : "minutes"}`;
    };
    minutes.addEventListener("focus", () => {
        (document.getElementById("timeLimitMinutes") as HTMLInputElement).checked = true;
    });
    menu.addEventListener("change", update);
    minutes.addEventListener("blur", update);
    update();  // Firefox keeps the choices when the page is reloaded
}

function setupYears(): void {
    const year = new Date().getFullYear();
    document.getElementById("current-year")!.textContent = String(year);
    (document.getElementById("inputYear") as HTMLInputElement).max = String(year + 1);
}
