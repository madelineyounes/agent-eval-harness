const assert = require('node:assert/strict');
const { test } = require('node:test');
const { archiveSnapshot, normalizeSnapshot, publishComment } = require('../scripts/publish_eval.cjs');

test('accepts aggregate data and rejects arbitrary Markdown', () => {
  const snapshot = {
    schema_version: 1,
    suites: [['review', 'Passed', 2, 0, 0, '2/2']],
    metrics: [['review', 'review-findings', 'No baseline', '100.0% (2/2)', '—', 0, '—', '—', '—']],
    comparison_keys: { review: 'a'.repeat(64) },
    comparisons: { review: { 'review-findings': { mean_score: null, cases: { ['b'.repeat(64)]: 'pass' } } } },
    base_revision: 'c'.repeat(40),
  };
  const normalized = normalizeSnapshot(snapshot);
  assert.equal(normalized.suites.length, 3);
  assert.equal(normalized.base_revision, snapshot.base_revision);
  assert.deepEqual(normalized.comparisons, snapshot.comparisons);
  snapshot.comparisons.review['review-findings'].cases['unsafe case'] = 'pass';
  assert.throws(() => normalizeSnapshot(snapshot), /case comparison/);
  snapshot.metrics[0][1] = '[open](https://example.com)';
  assert.throws(() => normalizeSnapshot(snapshot), /metric row/);
});

test('creates a PR table, updates it on retry, and skips stale attempts', async () => {
  const repo = { owner: 'owner', repo: 'harness' };
  const head = { sha: 'abc', ref: 'feature', repo: { id: 5 } };
  const run = { id: 2, run_number: 2, run_attempt: 1, head_sha: head.sha, head_branch: head.ref,
    head_repository: { id: 5, owner: { login: 'fork' } }, repository: { default_branch: 'main' } };
  const pr = { number: 3, head, state: 'open' };
  const comments = [];
  const github = {
    paginate: async (method) => method === 'pulls' ? [pr] : comments,
    rest: {
      pulls: { list: 'pulls' },
      issues: {
        listComments: 'comments',
        createComment: async ({ body }) => comments.push({ id: 1, body, user: { login: 'github-actions[bot]' } }),
        updateComment: async ({ body }) => { comments[0].body = body; },
      },
    },
  };
  const context = { repo, serverUrl: 'https://github.com', payload: { workflow_run: run } };
  const snapshot = { ...normalizeSnapshot(null), base_revision: 'c'.repeat(40) };
  await publishComment(github, context, snapshot);
  assert.match(comments[0].body, /\| review \| Skipped \|/);
  assert.match(comments[0].body, /Base commit `c{40}`/);
  pr.state = 'closed';
  pr.merged_at = '2026-12-02T00:00:00Z';
  run.run_attempt = 2;
  await publishComment(github, context, snapshot);
  const latest = comments[0].body;
  assert.match(latest, /eval-results 2 2/);
  run.run_attempt = 1;
  await publishComment(github, context, snapshot);
  assert.equal(comments.length, 1);
  assert.equal(comments[0].body, latest);
});

test('archives each attempt once on a dedicated branch', async () => {
  const files = new Map();
  const missing = Object.assign(new Error('Not found'), { status: 404 });
  let branch;
  const github = { rest: {
    git: {
      getRef: async () => { if (!branch) throw missing; },
      createRef: async ({ ref, sha }) => { branch = { ref, sha }; },
    },
    repos: {
      getContent: async ({ path }) => { if (!files.has(path)) throw missing; },
      createOrUpdateFileContents: async ({ path, content, branch }) => {
        assert.equal(branch, 'eval-history');
        assert.equal(files.has(path), false);
        files.set(path, JSON.parse(Buffer.from(content, 'base64').toString('utf8')));
      },
    },
  } };
  const sha = 'd'.repeat(40);
  const run = { id: 2, run_attempt: 1, head_sha: sha, event: 'pull_request', head_branch: 'main',
    repository: { default_branch: 'main' }, created_at: '2026-12-02T00:00:00Z' };
  const context = { repo: { owner: 'owner', repo: 'harness' }, sha: 'trusted', payload: { workflow_run: run } };
  const suiteNames = ['review', 'coding', 'docs'];
  const snapshot = normalizeSnapshot({ schema_version: 1,
    suites: suiteNames.map((name) => [name, 'Passed', 1, 0, 0, '1/1']),
    metrics: suiteNames.map((name) => [name, 'check', 'No baseline', '100.0% (1/1)', '—', 0, '—', '—', '—']),
    comparisons: Object.fromEntries(suiteNames.map((name) => [name, { check: { mean_score: null, cases: {} } }])),
    comparison_keys: Object.fromEntries(suiteNames.map((name) => [name, 'a'.repeat(64)])),
  });
  await archiveSnapshot(github, context, snapshot);
  await archiveSnapshot(github, context, snapshot);
  run.run_attempt = 2;
  await archiveSnapshot(github, context, snapshot);
  assert.deepEqual(branch, { ref: 'refs/heads/eval-history', sha: 'trusted' });
  assert.deepEqual([...files.keys()], ['runs/2026-12/2-1.json', 'runs/2026-12/2-2.json']);
  assert.equal(files.get('runs/2026-12/2-1.json').workflow_run.commit, sha);
  run.id = 3;
  run.event = 'workflow_dispatch';
  await archiveSnapshot(github, context, snapshot);
  assert.equal(files.get(`baselines/${sha}.json`).workflow_run.id, 3);
});
