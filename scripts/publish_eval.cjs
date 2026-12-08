const { readFileSync, lstatSync } = require('node:fs');
const { setTimeout: delay } = require('node:timers/promises');

const suites = ['review', 'coding', 'docs'];
const outcomes = ['Passed', 'Failed', 'Error', 'Skipped'];
const changes = ['Improvement', 'Regression', 'Mixed', 'Incomplete', 'Unchanged', 'No baseline', 'Incompatible baseline'];
const historyBranch = 'eval-history';
const marker = /^<!-- eval-results (\d+) (\d+) -->/;
const count = (value) => value === '—' || (Number.isSafeInteger(value) && value >= 0);
const matches = (value, pattern) => typeof value === 'string' && value.length <= 80 && pattern.test(value);
const number = (value) => value === '—' || matches(value, /^[+-]?\d+\.\d+$/);
const digest = (value) => matches(value, /^[0-9a-f]{64}$/);
const commit = (value) => matches(value, /^[0-9a-f]{40}$/);

function normalizeComparisons(data, metrics) {
  const result = {};
  for (const [suite, metric] of metrics) {
    const source = data?.[suite]?.[metric];
    if (!source) continue;
    const { cases, mean_score: mean } = source;
    if ((mean !== null && !Number.isFinite(mean)) || !cases || typeof cases !== 'object' || Array.isArray(cases)) {
      throw new Error('Invalid metric comparison data');
    }
    const entries = Object.entries(cases);
    if (!entries.every(([key, status]) => digest(key) && ['pass', 'fail', 'error'].includes(status))) {
      throw new Error('Invalid case comparison data');
    }
    result[suite] ??= {};
    result[suite][metric] = { cases: Object.fromEntries(entries), mean_score: mean };
  }
  return result;
}

function normalizeSnapshot(snapshot) {
  const suiteRows = new Map(suites.map((name) => [name, [name, 'Skipped', '—', '—', '—', '—']]));
  const comparisonKeys = {};
  if (snapshot === null) return { schema_version: 1, suites: [...suiteRows.values()], metrics: [], comparison_keys: comparisonKeys };
  if (snapshot?.schema_version !== 1 || !Array.isArray(snapshot.suites) || !Array.isArray(snapshot.metrics) ||
      snapshot.suites.length > suites.length || snapshot.metrics.length > 100) {
    throw new Error('Invalid evaluation snapshot');
  }
  for (const row of snapshot.suites) {
    if (!Array.isArray(row) || row.length !== 6 || !suiteRows.has(row[0]) || !outcomes.includes(row[1]) ||
        !row.slice(2, 5).every(count) || !(row[5] === '—' || matches(row[5], /^\d+\/\d+$/))) {
      throw new Error('Invalid suite row');
    }
    suiteRows.set(row[0], row);
    const key = snapshot.comparison_keys?.[row[0]];
    if (digest(key)) comparisonKeys[row[0]] = key;
  }
  for (const row of snapshot.metrics) {
    if (!Array.isArray(row) || row.length !== 9 || !suiteRows.has(row[0]) || !matches(row[1], /^[a-z0-9][a-z0-9-]*$/) ||
        !changes.includes(row[2]) || !(row[3] === '—' || matches(row[3], /^\d+\.\d+% \(\d+\/\d+\)$/)) ||
        !(row[4] === '—' || matches(row[4], /^[+-]\d+\.\d+ pp$/)) || !count(row[5]) || !row.slice(6).every(number)) {
      throw new Error('Invalid metric row');
    }
  }
  return {
    schema_version: 1, suites: [...suiteRows.values()], metrics: snapshot.metrics, comparison_keys: comparisonKeys,
    comparisons: normalizeComparisons(snapshot.comparisons, snapshot.metrics),
    base_revision: commit(snapshot.base_revision) ? snapshot.base_revision : null,
  };
}

function readSnapshot(path) {
  const info = lstatSync(path, { throwIfNoEntry: false });
  if (!info) return normalizeSnapshot(null);
  if (!info.isFile() || info.size > 64 * 1024) throw new Error('Evaluation snapshot must be a small JSON file');
  return normalizeSnapshot(JSON.parse(readFileSync(path, 'utf8')));
}

async function archiveSnapshot(github, context, snapshot) {
  const run = context.payload.workflow_run;
  const repo = context.repo;
  try {
    await github.rest.git.getRef({ ...repo, ref: `heads/${historyBranch}` });
  } catch (error) {
    if (error.status !== 404) throw error;
    try {
      await github.rest.git.createRef({ ...repo, ref: `refs/heads/${historyBranch}`, sha: context.sha });
    } catch (conflict) {
      if (![409, 422].includes(conflict.status)) throw conflict;
      await github.rest.git.getRef({ ...repo, ref: `heads/${historyBranch}` });
    }
  }

  const path = `runs/${run.created_at.slice(0, 7)}/${run.id}-${run.run_attempt}.json`;
  const record = { ...snapshot, workflow_run: {
    id: run.id, attempt: run.run_attempt, event: run.event, commit: run.head_sha,
    created_at: run.created_at, conclusion: run.conclusion, pull_requests: (run.pull_requests ?? []).map((pr) => pr.number),
  } };
  await writeArchive(github, repo, path, record);
  if (['push', 'workflow_dispatch'].includes(run.event) && run.head_branch === run.repository.default_branch &&
      commit(run.head_sha) && suites.every((suite) => snapshot.comparison_keys[suite] &&
        Object.keys(snapshot.comparisons?.[suite] ?? {}).length && snapshot.suites.some(([name, outcome]) =>
          name === suite && ['Passed', 'Failed'].includes(outcome)))) {
    await writeArchive(github, repo, `baselines/${run.head_sha}.json`, record);
  }
}

async function writeArchive(github, repo, path, record) {
  const { id, attempt: runAttempt } = record.workflow_run;
  const request = { ...repo, path, branch: historyBranch };
  for (let attempt = 0; attempt < 5; attempt++) {
    try {
      await github.rest.repos.getContent({ ...repo, path, ref: historyBranch });
      return;
    } catch (error) {
      if (error.status !== 404) throw error;
    }
    try {
      await github.rest.repos.createOrUpdateFileContents({
        ...request, message: `Record eval run ${id} attempt ${runAttempt}`,
        content: Buffer.from(JSON.stringify(record, null, 2) + '\n').toString('base64'),
      });
      return;
    } catch (error) {
      if (attempt === 4 || ![409, 422].includes(error.status)) throw error;
      await delay(250 * 2 ** attempt);
    }
  }
}

function table(columns, rows) {
  return [columns, columns.map(() => '---'), ...rows].map((row) => `| ${row.join(' | ')} |`).join('\n');
}

async function publishComment(github, context, snapshot) {
  const run = context.payload.workflow_run;
  if (!run.head_repository) return;
  const repo = context.repo;
  const candidates = await github.paginate(github.rest.pulls.list, {
    ...repo, state: 'all', base: run.repository.default_branch,
    head: `${run.head_repository.owner.login}:${run.head_branch}`,
  });
  const pr = candidates.find(({ head, state, merged_at }) => (state === 'open' || merged_at) &&
    head.sha === run.head_sha && head.ref === run.head_branch && head.repo?.id === run.head_repository.id);
  if (!pr) return;

  const comments = await github.paginate(github.rest.issues.listComments, { ...repo, issue_number: pr.number });
  const existing = comments.find((comment) => comment.user?.login === 'github-actions[bot]' && marker.test(comment.body));
  if (existing) {
    const [, number, attempt] = existing.body.match(marker).map(Number);
    if (number > run.run_number || (number === run.run_number && attempt >= run.run_attempt)) return;
  }
  const body = [
    `<!-- eval-results ${run.run_number} ${run.run_attempt} -->\n## Evaluation results`,
    table(['Suite', 'Result', 'Passed', 'Failed', 'Errors', 'Completed'], snapshot.suites),
  ];
  if (snapshot.base_revision) body.push(`Base commit \`${snapshot.base_revision}\`.`);
  if (snapshot.metrics.length) {
    body.push(table(['Suite', 'Metric', 'Change', 'Pass rate', 'Delta', 'Scored', 'Mean', 'Sample SD', 'Mean delta'], snapshot.metrics));
  }
  const link = `${context.serverUrl}/${repo.owner}/${repo.repo}/actions/runs/${run.id}/attempts/${run.run_attempt}`;
  body.push(`[Workflow run and replay report artifact](${link})`);
  const payload = { ...repo, body: body.join('\n\n') };
  if (existing) await github.rest.issues.updateComment({ ...payload, comment_id: existing.id });
  else await github.rest.issues.createComment({ ...payload, issue_number: pr.number });
}

module.exports = { archiveSnapshot, normalizeSnapshot, publishComment, readSnapshot };
