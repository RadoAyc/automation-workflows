// Runs the JavaScript inside each n8n Code node against sample input.
// Usage: node --test tests/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const load = (name) => JSON.parse(readFileSync(join(here, '..', 'n8n', name), 'utf8'));

function codeNode(workflow, name) {
  const node = workflow.nodes.find((n) => n.name === name);
  assert.ok(node, `node ${name} exists`);
  return node.parameters.jsCode;
}

// n8n exposes $input, $env and $('Node name') inside Code nodes. Mock the parts we use.
function runCode(code, { items, env = {} }) {
  const fn = new Function('$input', '$env', code);
  const input = {
    all: () => items,
    first: () => items[0],
  };
  return fn(input, env);
}

const intake = load('lead-intake-validation.json');
const invoice = load('invoice-arithmetic-check.json');
const digest = load('scheduled-news-digest.json');

const validLead = {
  headers: { 'x-api-key': 'test-key' },
  json: {
    body: { name: 'Sara Benali', email: 'Sara@Example.com', message: 'We run two shops and need offline sales.', language: 'fr' },
  },
};

test('lead intake accepts a valid lead and normalises it', () => {
  const [out] = runCode(codeNode(intake, 'Validate lead'), {
    items: [validLead],
    env: { INTAKE_API_KEY: 'test-key' },
  });
  assert.equal(out.json.valid, true);
  assert.equal(out.json.lead.email, 'sara@example.com');
  assert.equal(out.json.lead.language, 'fr');
});

test('lead intake rejects a wrong or missing API key', () => {
  const [out] = runCode(codeNode(intake, 'Validate lead'), {
    items: [{ ...validLead, headers: { 'x-api-key': 'wrong' } }],
    env: { INTAKE_API_KEY: 'test-key' },
  });
  assert.equal(out.json.valid, false);
  assert.deepEqual(out.json.errors, ['unauthorised']);
});

test('lead intake reports each invalid field and falls back to English', () => {
  const [out] = runCode(codeNode(intake, 'Validate lead'), {
    items: [{ headers: { 'x-api-key': 'k' }, json: { body: { name: 'A', email: 'not-an-email', message: 'short', language: 'de' } } }],
    env: { INTAKE_API_KEY: 'k' },
  });
  assert.equal(out.json.valid, false);
  assert.deepEqual(out.json.errors.sort(), ['email', 'message', 'name']);
  assert.equal(out.json.lead.language, 'en');
});

const invoiceItem = (body) => ({ json: { body } });

test('invoice check passes when quantities, prices and total agree', () => {
  const [out] = runCode(codeNode(invoice, 'Check arithmetic'), {
    items: [invoiceItem({
      supplier: 'Example Foods',
      date: '2026-11-03',
      lines: [
        { qty: 2, unit_price: '12.50', line_total: '25.00' },
        { qty: 1.5, unit_price: '10.00', line_total: '15.00' },
      ],
      total: '40.00',
    })],
  });
  assert.equal(out.json.needs_review, false);
  assert.deepEqual(out.json.issues, []);
});

test('invoice check flags a line that does not multiply out', () => {
  const [out] = runCode(codeNode(invoice, 'Check arithmetic'), {
    items: [invoiceItem({
      lines: [{ qty: 3, unit_price: '10.00', line_total: '29.00' }],
      total: '29.00',
    })],
  });
  assert.equal(out.json.needs_review, true);
  assert.match(out.json.issues[0], /line 1: quantity x unit price/);
});

test('invoice check flags lines that do not add up to the total', () => {
  const [out] = runCode(codeNode(invoice, 'Check arithmetic'), {
    items: [invoiceItem({
      lines: [{ qty: 1, unit_price: '10.00', line_total: '10.00' }],
      total: '12.00',
    })],
  });
  assert.equal(out.json.needs_review, true);
  assert.ok(out.json.issues.includes('lines do not add up to the total'));
});

test('invoice check uses integer cents, so 0.1 + 0.2 style sums are exact', () => {
  const [out] = runCode(codeNode(invoice, 'Check arithmetic'), {
    items: [invoiceItem({
      lines: [
        { qty: 1, unit_price: '0.10', line_total: '0.10' },
        { qty: 1, unit_price: '0.20', line_total: '0.20' },
      ],
      total: '0.30',
    })],
  });
  assert.equal(out.json.needs_review, false);
});

test('invoice check rejects an empty invoice', () => {
  const [out] = runCode(codeNode(invoice, 'Check arithmetic'), { items: [invoiceItem({ lines: [] })] });
  assert.ok(out.json.issues.includes('no lines'));
});

test('news digest keeps recent unique items only, capped at ten', () => {
  const now = new Date();
  const recent = now.toUTCString();
  const old = new Date(now.getTime() - 3 * 24 * 3600 * 1000).toUTCString();
  const items = [
    { json: { title: 'A', link: 'https://news.example/a', pubDate: recent } },
    { json: { title: 'A again', link: 'https://news.example/a', pubDate: recent } },
    { json: { title: 'Old', link: 'https://news.example/old', pubDate: old } },
    { json: { title: 'No link', pubDate: recent } },
    { json: { title: 'B', link: 'https://news.example/b', isoDate: now.toISOString() } },
  ];
  const out = runCode(codeNode(digest, 'Recent and unique'), { items });
  assert.deepEqual(out.map((i) => i.json.title), ['A', 'B']);
});

test('no Code node contains a literal URL or credential', () => {
  for (const wf of [intake, invoice, digest]) {
    for (const node of wf.nodes) {
      if (!node.parameters) continue;
      const text = JSON.stringify(node.parameters);
      assert.doesNotMatch(text, /https?:\/\/(?!news\.example)/, `${node.name} has a literal URL`);
      assert.doesNotMatch(text, /AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{20,}|xox[bp]-/, `${node.name} has a credential`);
    }
  }
});
