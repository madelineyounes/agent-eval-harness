const assert = require('node:assert/strict');
const test = require('node:test');
const { archiveResults, summarizeReports } = require('../scripts/archive_eval.cjs');

const counts = { pass: 1, fail: 0, error: 0 };
const report = {
  schema_version: 1,
  dataset_source: 'synthetic',
  status: 'pass',
  selected_metrics: ['review-findings'],
  evaluation: { comparison_key: 'a'.repeat(64) },
  cases: [{ run: { final_response: 'private response' } }],
  summary: {
    cases: { overall: { counts } },
    metrics: {
      'review-findings': { overall: { counts, score_count: 0, mean_score: null, score_stddev: null } },
      'arbitrary-name': { overall: { counts } },
    },
  },
};

test('publishes only allowlisted fields from completed, failing, and missing suites', () => {
  const failing = {
    ...report, status: 'fail',
    summary: { cases: { overall: { counts: { pass: 0, fail: 1, error: 0 } } }, metrics: {} },
  };
  const suites = summarizeReports({ review: report, coding: failing });
  assert.deepEqual(Object.keys(suites.review.metrics), ['review-findings']);
  assert.equal(suites.review.comparison_key, 'a'.repeat(64));
  assert.equal(suites.coding.status, 'fail');
  assert.equal(suites.docs.status, 'missing');
  assert.doesNotMatch(JSON.stringify(suites), /private response|arbitrary-name/);
  assert.equal(summarizeReports({ review: { ...report, dataset_source: 'real' } }).review.status, 'unavailable');
  assert.equal(summarizeReports({ review: { schema_version: 1, status: 'error' } }).review.status, 'error');
});

test('creates the history branch and retries a concurrent write without duplicating an attempt', async () => {
  const files = new Map();
  let ready = false;
  let writes = 0;
  const error = (status) => Object.assign(new Error(String(status)), { status });
  const github = { rest: {
    git: {
      async getRef() {
        if (!ready) throw error(404);
      },
      async createRef({ ref, sha }) {
        assert.equal(ref, 'refs/heads/eval-history');
        assert.equal(sha, 'b'.repeat(40));
        ready = true;
      },
    },
    repos: {
      async getContent({ path }) {
        if (!files.has(path)) throw error(404);
        return { data: { content: files.get(path) } };
      },
      async createOrUpdateFileContents({ branch, path, content }) {
        assert.equal(branch, 'eval-history');
        writes += 1;
        if (writes === 1) throw error(409);
        assert.ok(!files.has(path));
        files.set(path, content);
      },
    },
  } };
  const context = {
    repo: { owner: 'org', repo: 'harness' }, sha: 'b'.repeat(40),
    payload: { workflow_run: {
      id: 100, run_attempt: 2, workflow_id: 7, head_sha: 'c'.repeat(40),
      event: 'pull_request', conclusion: 'failure', pull_requests: [{ number: 42 }],
    } },
  };
  const suites = summarizeReports({ review: report });
  await archiveResults(github, context, suites);
  await archiveResults(github, context, suites);
  const file = JSON.parse(Buffer.from(files.get('runs/100/2.json'), 'base64'));
  assert.equal(files.size, 1);
  assert.deepEqual(file.workflow_run, {
    id: 100, attempt: 2, workflow_id: 7, head_sha: 'c'.repeat(40),
    event: 'pull_request', conclusion: 'failure', pull_requests: [42],
  });
  assert.deepEqual(file.suites, suites);
  assert.equal(writes, 2);
});
