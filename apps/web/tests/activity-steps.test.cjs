// Pure-logic tests for the chat activity steps and the diff parser (no browser, no React).
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

function load(file) {
  const source = readFileSync(path.join(__dirname, '../src/lib', file), 'utf8');
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const exports = {};
  vm.runInNewContext(compiled, { exports, require: () => ({}) });
  return exports;
}

// Objects built inside the vm context have another realm's prototypes; compare plain copies.
const plain = (value) => JSON.parse(JSON.stringify(value));
const activity = load('activity.ts');
const diff = load('diff.ts');

const call = (tool, extra = {}) => ({ tool, status: 'ok', ...extra });

test('consecutive calls of one kind become a single readable step, in order', () => {
  const steps = activity.buildActivitySteps([
    call('github_file_tree'),
    call('github_read_file', { arguments: { path: 'a.py' } }),
    call('github_read_file', { arguments: { path: 'b.py' } }),
    call('github_read_file', { arguments: { path: 'a.py' } }),
    call('security_scan', { security_scan: { coverage: { files_scanned: ['a', 'b', 'c'] }, findings: [{}, {}] } }),
    call('write_file', { arguments: { path: 'src/x.py', content: 'SECRET BODY' } }),
    call('write_file', { arguments: { path: 'src/y.py', content: 'x' } }),
    call('terminal_exec', { arguments: { command: 'npm run build' }, exit_code: 0, duration_ms: 1500 }),
    call('git_diff'),
    call('prepare_draft_pr', { arguments: { title: 'Fix XSS' } }),
  ]);
  assert.deepEqual(
    plain(steps.map((s) => s.title)),
    [
      'Browsed the file tree, read 2 files',
      'Scanned 3 files for vulnerabilities',
      'Edited 2 files',
      'Ran 1 command',
      'Reviewed the changes',
      'Prepared a draft pull request',
    ],
  );
  assert.equal(steps[1].subtitle, '2 potential findings');
  assert.equal(steps[2].subtitle, 'src/x.py, src/y.py');
  assert.equal(steps[3].subtitle, 'npm run build');
  assert.equal(steps[3].durationMs, 1500);
});

test('step items never carry file contents, only paths and commands', () => {
  const [step] = activity.buildActivitySteps([call('write_file', { arguments: { path: 'a.py', content: 'TOP SECRET' } })]);
  assert.equal(JSON.stringify(step).includes('TOP SECRET'), false);
  assert.equal(step.items[0].path, 'a.py');
});

test('failed and blocked work is marked, with the reason, instead of looking successful', () => {
  const steps = activity.buildActivitySteps([
    call('write_file', { status: 'blocked', error: 'ProhibitedPath', arguments: { path: '.env' } }),
    call('terminal_exec', { status: 'failed', exit_code: 2, arguments: { command: 'pytest' } }),
    call('run_verification', { status: 'failed', verification: { check_name: 'pytest', passed: false, exit_code: 1 } }),
  ]);
  assert.equal(steps[0].title, 'Could not edit 1 file');
  assert.equal(steps[0].status, 'blocked');
  assert.equal(steps[0].items[0].detail, 'ProhibitedPath');
  assert.equal(steps[1].status, 'failed');
  assert.equal(steps[1].subtitle, '1 failed');
  assert.equal(steps[2].status, 'failed');
  assert.equal(steps[2].title, 'Ran pytest');
  assert.equal(steps[2].subtitle, '1 failed');
});

test('a test command is shown as a verification step and passing checks say so', () => {
  const [step] = activity.buildActivitySteps([
    call('terminal_exec', { exit_code: 0, arguments: { command: 'pytest -q' }, verification: { check_name: 'pytest -q', passed: true, exit_code: 0 } }),
    call('run_verification', { status: 'passed', verification: { check_name: 'ruff', passed: true, exit_code: 0 } }),
  ]);
  assert.equal(step.kind, 'verify');
  assert.equal(step.title, 'Checked 2 verifications');
  assert.equal(step.subtitle, 'passed');
  assert.equal(step.status, 'ok');
});

test('older messages that stored a single tool still produce a step', () => {
  const calls = activity.toolCallsOf({ tool_call_json: { tool: 'terminal_exec', arguments: { command: 'ls' }, exit_code: 0 } });
  assert.equal(calls.length, 1);
  assert.equal(activity.buildActivitySteps(calls)[0].title, 'Ran 1 command');
  assert.deepEqual(plain(activity.toolCallsOf({ tool_call_json: null })), []);
  assert.deepEqual(plain(activity.toolCallsOf({ tool_call_json: { calls: [null, 'x', { tool: 'git_diff' }] } }).map((c) => c.tool)), ['git_diff']);
});

test('edited paths are unique and only count edits that succeeded', () => {
  const steps = activity.buildActivitySteps([
    call('write_file', { arguments: { path: 'a.py' } }),
    call('write_file', { arguments: { path: 'a.py' } }),
    call('write_file', { status: 'failed', arguments: { path: 'b.py' } }),
  ]);
  assert.deepEqual(plain(activity.editedPaths(steps)), ['a.py']);
  assert.equal(activity.hasWorkspaceEdits(steps), true);
  assert.equal(activity.hasWorkspaceEdits(activity.buildActivitySteps([call('git_diff')])), false);
});

test('lockfile fixes count as workspace edits even though they name no file', () => {
  const steps = activity.buildActivitySteps([call('fix_lockfile_vulnerabilities', { exit_code: 0, arguments: { directory: 'apps/web' } })]);
  assert.equal(steps[0].title, 'Updated the dependency lockfile');
  assert.deepEqual(plain(activity.editedPaths(steps)), []);
  assert.equal(activity.hasWorkspaceEdits(steps), true);
});

test('durations read naturally', () => {
  assert.equal(activity.formatDuration(400), '<1s');
  assert.equal(activity.formatDuration(12_000), '12s');
  assert.equal(activity.formatDuration(125_000), '2m 5s');
  assert.equal(activity.formatDuration(undefined), null);
  assert.equal(activity.formatDuration(-1), null);
});

test('a patch is numbered from each hunk header with the right line kinds', () => {
  const lines = diff.parsePatch(['@@ -10,3 +20,4 @@ def f():', ' keep', '-old', '+new', '+extra', '\\ No newline at end of file', '@@ -40 +50 @@', '-gone'].join('\n'));
  assert.deepEqual(
    plain(lines.map((l) => [l.kind, l.oldNo, l.newNo, l.text])),
    [
      ['hunk', null, null, '@@ -10,3 +20,4 @@ def f():'],
      ['context', 10, 20, 'keep'],
      ['del', 11, null, 'old'],
      ['add', null, 21, 'new'],
      ['add', null, 22, 'extra'],
      ['note', null, null, 'No newline at end of file'],
      ['hunk', null, null, '@@ -40 +50 @@'],
      ['del', 40, null, 'gone'],
    ],
  );
  assert.deepEqual(plain(diff.parsePatch('')), []);
});

test('path splitting and the large-diff rule', () => {
  assert.deepEqual(plain(diff.splitPath('apps/web/page.tsx')), { dir: 'apps/web/', name: 'page.tsx' });
  assert.deepEqual(plain(diff.splitPath('README.md')), { dir: '', name: 'README.md' });
  assert.equal(diff.isLargeDiff(2, 40, 10), false);
  assert.equal(diff.isLargeDiff(11, 1, 1), true);
  assert.equal(diff.isLargeDiff(2, 500, 200), true);
});

test('object errors (as real runs record them) are shown as text and never crash the steps', () => {
  const steps = activity.buildActivitySteps([
    call('write_file', { status: 'failed', arguments: { path: 'a.py' }, error: { code: 'ProhibitedPath', message: 'Path is protected' } }),
    call('terminal_exec', { status: 'failed', arguments: { command: 'x' }, error: { detail: 'timed out' } }),
    call('github_read_file', { status: 'failed', arguments: { path: 'b.py' }, error: { weird: [1, 2] } }),
  ]);
  assert.equal(steps[0].items[0].detail, 'Path is protected');
  assert.equal(steps[1].items[0].detail, 'timed out');
  assert.equal(steps[2].items[0].detail, '{"weird":[1,2]}');
});

test('malformed records of any shape still produce steps instead of throwing', () => {
  const oddities = [
    {}, { tool: 42 }, { tool: 'terminal_exec', arguments: null }, { tool: 'terminal_exec', arguments: 'ls' },
    { tool: 'write_file', arguments: [] }, { tool: 'security_scan', security_scan: { coverage: null, findings: 'x' } },
    { tool: 'run_verification', verification: 'yes', status: 7 }, { tool: 'search_code', arguments: { query: { a: 1 } } },
    { tool: 'prepare_draft_pr', arguments: { title: 12 } }, { tool: 'unknown_tool', error: true, status: 'failed' },
    { tool: 'git_diff', duration_ms: 'fast', exit_code: '0' },
  ];
  assert.doesNotThrow(() => {
    const steps = activity.buildActivitySteps(oddities);
    activity.editedPaths(steps);
    activity.hasWorkspaceEdits(steps);
    JSON.stringify(steps);
  });
});

test('changed words are marked on lines that are edits of each other', () => {
  const lines = diff.parsePatch(
    ['@@ -1,3 +1,3 @@', ' keep', "-const url = 'postgresql://user:password@host/db';", "+const url = 'postgresql://test_user:test_password@host/db';", ' end'].join('\n'),
  );
  const removed = lines.find((l) => l.kind === 'del');
  const added = lines.find((l) => l.kind === 'add');
  const marked = (line) => plain(line.emphasis).map(([a, b]) => line.text.slice(a, b));
  assert.deepEqual(marked(removed), ['user:password']);
  assert.deepEqual(marked(added), ['test_user:test_password']);
  assert.equal(lines.find((l) => l.kind === 'context').emphasis, undefined);
});

test('unrelated removed and added lines get no word marks', () => {
  const lines = diff.parsePatch(['@@ -1,2 +1,2 @@', '-alpha beta gamma', '+x = 1', ' tail'].join('\n'));
  assert.equal(lines.find((l) => l.kind === 'del').emphasis, undefined);
  assert.equal(lines.find((l) => l.kind === 'add').emphasis, undefined);
});

test('a longer removed block pairs each line with its closest added line', () => {
  const lines = diff.parsePatch(
    ['@@ -1,3 +1,2 @@', '-first = 1', '-dropped line entirely different', '-last = 2', '+first = 10', '+last = 20'].join('\n'),
  );
  const added = lines.filter((l) => l.kind === 'add');
  const removed = lines.filter((l) => l.kind === 'del');
  assert.deepEqual(plain(added[0].emphasis).map(([a, b]) => added[0].text.slice(a, b)), ['10']);
  assert.deepEqual(plain(added[1].emphasis).map(([a, b]) => added[1].text.slice(a, b)), ['20']);
  assert.equal(removed[1].emphasis, undefined);
});