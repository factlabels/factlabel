// Runs an exported browser version with the reference models of its kind, in Node:
//   npm install && node run.mjs <exported folder>
// The browser cannot stop what takes too long, so there the label has some estimations.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { loadPyodide, version } from 'pyodide';

const site = path.resolve(process.argv[2]);
const ESTIMATED = {  // model -> the properties that are not those of the reference
    Pizza_z3: ['Configurations'],
    Pizzas_z3_groupcardinality: ['Configurations'],
    busybox_simple: ['Configurations', 'Total variability', 'Partial variability'],
};
const WITHOUT_BDD = ['busybox_simple'];

const server = http.createServer((request, response) => {
    const file = path.join(site, decodeURIComponent(new URL(request.url, 'http://localhost').pathname));
    if (!file.startsWith(site) || !fs.existsSync(file)) return response.writeHead(404).end();
    response.writeHead(200, { 'content-length': fs.statSync(file).size }).end(fs.readFileSync(file));
}).listen(0, '127.0.0.1');
await new Promise(ready => server.on('listening', ready));

const page = fs.readFileSync(path.join(site, 'index.html'), 'utf8');
const config = JSON.parse(/id="config">(.*?)<\/script>/.exec(page)[1]);
const tests = path.resolve(import.meta.dirname, `../../packages/${config.browser.service}/tests`);
const models = fs.readdirSync(path.join(tests, 'models'));
assert.equal(config.browser.pyodide, version, 'package.json has another version of Pyodide');
const wheels = config.browser.wheels.map(wheel => `http://127.0.0.1:${server.address().port}/${wheel}`);
const { PyodideEngine } = await import(path.join(site, 'static/js/PyodideEngine.js'));
let python;
const engine = new PyodideEngine({ ...config.browser, wheels }, async () => python = await loadPyodide());
await engine.initialize(() => {});

for (const file of models) {
    const model = path.parse(file).name;

    engine.writeFile(file, fs.readFileSync(path.join(tests, 'models', file)));
    const start = Date.now(), percentages = [];
    const { name, label } = await engine.fromFile(file, { inputAuthor: `O'Hara """ \\` }, false, p => percentages.push(p));
    assert.equal(name, model);
    assert.deepEqual(percentages, percentages.toSorted((a, b) => a - b));
    assert.equal(label.metadata.find(p => p.name === 'Author').value, `O'Hara  \\`);
    const reference = JSON.parse(fs.readFileSync(path.join(tests, 'reference', `${model}.json`)));
    for (const section of ['metrics', 'analysis']) {
        const actual = new Map(label[section].map(p => [p.name, p]));
        for (const expected of reference[section]) {
            if (ESTIMATED[model]?.includes(expected.name)) continue;
            if (!actual.has(expected.name) && WITHOUT_BDD.includes(model)) continue;
            assert.deepEqual(sorted(actual.get(expected.name)), sorted(expected), `${model}: ${expected.name}`);
        }
    }
    engine.writeFile('saved.json', new TextEncoder().encode(JSON.stringify(label)));
    assert.deepEqual((await engine.fromJSON('saved.json', () => {})).label, label);
    console.log(`${model}: ${Date.now() - start} ms`);
}
await python.runPythonAsync(`
import zipfile
with zipfile.ZipFile('several.zip', 'w') as file:
    for name in ('${models.at(-1)}', '${models.at(-2)}'):
        file.write(name)
    file.writestr('broken${path.extname(models[0])}', 'this is not a model')
`);
const { label: dataset } = await engine.fromFile('several.zip', { inputName: 'Several' }, false, () => {});
assert.deepEqual(dataset.dataset.models, [models.at(-1), models.at(-2)]);
assert.deepEqual(Object.keys(dataset.dataset.failures), [`broken${path.extname(models[0])}`]);
assert.equal(dataset.metadata.find(p => p.name === 'Name').value, 'Several');
assert.ok(dataset.analysis[0].summary.length && dataset.metrics[0].summary.length);
await assert.rejects(engine.fromFile(`missing${path.extname(models[0])}`, {}, false, () => {}), { message: /^Error reading .+ from missing/ });
console.log('The browser version gives the reference results.');
process.exit(0);

// Each solver may give the features in a different order.
function sorted(property) {
    return Array.isArray(property?.value) ? { ...property, value: property.value.toSorted() } : property;
}
