// Optional Node.js check that the browser tool (site/assets/tool.js) matches the
// Python script on the fictional sample data.
// Run from the repository root: node tests/test_tool.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const toolPath = path.resolve(root, '..', 'site', 'assets', 'tool.js');

if (!fs.existsSync(toolPath)) {
  console.log('SKIP: site/assets/tool.js not next to this repository (website checkout only).');
  process.exit(0);
}

const code = fs.readFileSync(toolPath, 'utf8');
const window = {};
const document = {
  readyState: 'complete',
  getElementById: () => null,
  addEventListener: () => {},
  querySelectorAll: () => []
};
vm.runInContext(code, vm.createContext({ window, document, console, Blob: globalThis.Blob }));
const T = window.MOR_TOOL;
assert.ok(T, 'window.MOR_TOOL should be exposed');

// The built-in samples must stay identical to samples/*.csv
const normalize = (text) => text.replace(/\r\n/g, '\n').trim();
const sampleSubs = normalize(fs.readFileSync(path.join(root, 'samples', 'sample_paddle_subscriptions.csv'), 'utf8'));
const sampleApp = normalize(fs.readFileSync(path.join(root, 'samples', 'sample_app_access.csv'), 'utf8'));
assert.equal(T.SAMPLE_SUBSCRIPTIONS.trim(), sampleSubs);
assert.equal(T.SAMPLE_ACCESS.trim(), sampleApp);

const subs = T.parseCSV(T.SAMPLE_SUBSCRIPTIONS);
const app = T.parseCSV(T.SAMPLE_ACCESS);
assert.equal(subs.length, 12);
assert.equal(app.length, 12);

const report = T.reconcile(subs, app, T.parseTS(T.SAMPLE_NOW), 10);
assert.deepEqual(JSON.parse(JSON.stringify(report.summary)), {
  subscriptions_checked: 12,
  app_rows_checked: 12,
  critical: 2,
  warnings: 2,
  pending: 1
});
assert.deepEqual(JSON.parse(JSON.stringify(report.affected_recurring_value)), [
  { currency: 'USD', amount: 58, text: '$58.00' }
]);
const types = (items) => JSON.parse(JSON.stringify(items.map((i) => i.type)));
assert.deepEqual(types(report.critical), ['active_no_access', 'inactive_access_enabled']);
assert.deepEqual(types(report.warnings), ['plan_mismatch', 'local_missing_in_paddle']);

// Quoted fields and CRLF
const parsed = T.parseCSV('a,b\r\n"x, y","he said ""hi"""\r\n');
assert.deepEqual(JSON.parse(JSON.stringify(parsed)), [{ a: 'x, y', b: 'he said "hi"' }]);

// Naive timestamps are treated as UTC
assert.equal(T.parseTS('2026-12-20T10:00:00'), Date.parse('2026-12-20T10:00:00Z'));

const md = T.renderMarkdown(report);
assert.match(md, /Critical findings \| 2 \|/);
assert.match(md, /\$58\.00/);
console.log('OK: browser tool matches the fictional sample report');
