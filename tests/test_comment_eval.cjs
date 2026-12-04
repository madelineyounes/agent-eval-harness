const assert = require('node:assert/strict');
const test = require('node:test');
const { formatResults, publishPullRequestResults } = require('../scripts/comment_eval.cjs');

const sha = 'a'.repeat(40);
const base = 'b'.repeat(40);
const key = 'c'.repeat(64);
const counts = (pass, fail, error = 0) => ({ pass, fail, error });
const review = (pass, fail) => ({
  status: fail ? 'fail' : 'pass', comparison_key: key, counts: counts(pass, fail),
  metrics: { 'review-findings': { counts: counts(pass, fail), score_count: 0, mean_score: null } },
});
const suites = { review: review(1, 1), coding: { status: 'error' }, docs: { status: 'missing' } };
const baseline = { suites: { review: review(2, 0) } };
const run = {
  id: 10, run_number: 7, run_attempt: 2, head_sha: sha, head_repository: { id: 99 },
  pull_requests: [{ number: 9, base: { sha: base } }],
};

test('shows expected suites and the same baseline delta as the dashboard', () => {
  const body = formatResults(run, suites, baseline, 'https://github.com/org/harness', 123);
  assert.match(body, /^### Pomona evaluation results$/m);
  assert.match(body, /\| coding \| Error \|/);
  assert.match(body, /\| docs \| Missing \|/);
  assert.match(body, /50\.0% \(1\/2\).*Regression.*-50\.0 pp/);
  assert.match(body, /actions\/runs\/10\/attempts\/2/);
  assert.match(body, /actions\/runs\/10\/artifacts\/123/);
  assert.match(formatResults(run, suites, { suites: { review: { ...review(2, 0), comparison_key: 'different' } } },
    'https://github.com/org/harness'), /Incompatible baseline/);
});

test('posts once, updates a rerun, and ignores stale results', async () => {
  const comments = [];
  let updates = 0;
  const pull = {
    number: 9, base: { ref: 'main', repo: { full_name: 'org/harness' } },
    head: { sha, repo: { id: 99 } },
  };
  const api = {
    async listComments() { return comments; },
    async listPullRequestsAssociatedWithCommit() { return [pull]; },
    async listWorkflowRunArtifacts() { return [{ id: 123, name: 'replay-reports-2', expired: false }]; },
  };
  const github = {
    paginate: (method, args) => method(args),
    rest: {
      pulls: { async get() { return { data: pull }; } },
      actions: { listWorkflowRunArtifacts: api.listWorkflowRunArtifacts,
        async listWorkflowRuns() { return { data: { workflow_runs: [] } }; } },
      repos: { listPullRequestsAssociatedWithCommit: api.listPullRequestsAssociatedWithCommit },
      issues: {
        listComments: api.listComments,
        async createComment({ body }) {
          comments.push({ id: 1, user: { login: 'github-actions[bot]' }, body });
        },
        async updateComment({ comment_id, body }) {
          assert.equal(comment_id, 1);
          comments[0].body = body;
          updates += 1;
        },
      },
    },
  };
  const context = {
    repo: { owner: 'org', repo: 'harness' }, serverUrl: 'https://github.com',
    payload: { repository: { full_name: 'org/harness', default_branch: 'main' }, workflow_run: run },
  };
  await publishPullRequestResults(github, context, suites);
  await publishPullRequestResults(github, context, suites);
  context.payload.workflow_run = { ...run, run_attempt: 3, pull_requests: [] };
  await publishPullRequestResults(github, context, suites);
  context.payload.workflow_run = { ...run, run_number: 6, run_attempt: 8 };
  await publishPullRequestResults(github, context, suites);
  pull.head.sha = base;
  context.payload.workflow_run = { ...run, run_number: 8, run_attempt: 1 };
  await publishPullRequestResults(github, context, suites);
  assert.equal(comments.length, 1);
  assert.equal(updates, 1);
  assert.match(comments[0].body, /agent-eval-results 7 3/);
});
