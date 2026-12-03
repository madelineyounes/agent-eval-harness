const { lstatSync, readFileSync } = require('node:fs');
const { join } = require('node:path');
const { setTimeout: wait } = require('node:timers/promises');

const HISTORY = 'eval-history';
const STATUSES = ['pass', 'fail', 'error'];
const SUITES = {
  review: ['review-findings'],
  coding: ['patch-verification', 'completion-claim'],
  docs: ['tool-call-contract', 'response-expectations'],
};

function count(value) {
  return Number.isSafeInteger(value) && value >= 0 && value <= 10_000 ? value : null;
}

function score(value) {
  return Number.isFinite(value) && value >= 0 && value <= 1 ? value : null;
}

function summarizeCounts(group) {
  return Object.fromEntries(STATUSES.map((status) => [status, count(group?.counts?.[status])]));
}

function summarizeReports(reports) {
  const suites = {};
  for (const [suite, metrics] of Object.entries(SUITES)) {
    const report = reports[suite];
    if (report === undefined) {
      suites[suite] = { status: 'missing' };
      continue;
    }
    if (report?.schema_version === 1 && report.status === 'error' && !report.summary) {
      suites[suite] = { status: 'error' };
      continue;
    }
    if (report?.schema_version !== 1 || report.dataset_source !== 'synthetic' || !STATUSES.includes(report.status)) {
      suites[suite] = { status: 'unavailable' };
      continue;
    }
    const key = report.evaluation?.comparison_key;
    const summary = {
      status: report.status,
      comparison_key: typeof key === 'string' && /^[a-f0-9]{64}$/.test(key) ? key : null,
      counts: summarizeCounts(report.summary?.cases?.overall),
      metrics: {},
    };
    for (const metric of metrics) {
      const group = report.summary?.metrics?.[metric]?.overall;
      if (!group) continue;
      summary.metrics[metric] = {
        counts: summarizeCounts(group),
        score_count: count(group.score_count),
        mean_score: score(group.mean_score),
        score_stddev: score(group.score_stddev),
      };
    }
    suites[suite] = summary;
  }
  return suites;
}

function readReports(directory) {
  const reports = {};
  for (const suite of Object.keys(SUITES)) {
    const path = join(directory, suite + '.json');
    try {
      const file = lstatSync(path);
      reports[suite] = file.isFile() && file.size <= 128 * 1024 ? JSON.parse(readFileSync(path, 'utf8')) : null;
    } catch (error) {
      if (error.code === 'ENOENT') continue;
      if (!(error instanceof SyntaxError)) throw error;
      reports[suite] = null;
    }
  }
  return summarizeReports(reports);
}

async function ensureBranch(github, repo, sha) {
  const ref = 'heads/' + HISTORY;
  try {
    await github.rest.git.getRef({ ...repo, ref });
  } catch (error) {
    if (error.status !== 404) throw error;
    try {
      await github.rest.git.createRef({ ...repo, ref: 'refs/' + ref, sha });
    } catch (creationError) {
      if (![409, 422].includes(creationError.status)) throw creationError;
      await github.rest.git.getRef({ ...repo, ref });
    }
  }
}

async function archiveResults(github, context, suites) {
  const { repo, sha } = context;
  const run = context.payload.workflow_run;
  const path = 'runs/' + run.id + '/' + run.run_attempt + '.json';
  const artifact = {
    schema_version: 1,
    workflow_run: {
      id: run.id, attempt: run.run_attempt, workflow_id: run.workflow_id, head_sha: run.head_sha,
      event: run.event, conclusion: run.conclusion,
      pull_requests: (run.pull_requests || []).map((pr) => pr.number),
    },
    suites,
  };
  const content = Buffer.from(JSON.stringify(artifact, null, 2) + '\n').toString('base64');

  await ensureBranch(github, repo, sha);
  for (let attempt = 0; ; attempt += 1) {
    try {
      await github.rest.repos.getContent({ ...repo, path, ref: HISTORY });
      return path;
    } catch (error) {
      if (error.status !== 404) throw error;
    }
    try {
      await github.rest.repos.createOrUpdateFileContents({
        ...repo, path, branch: HISTORY, message: 'Archive evaluation ' + run.id + ' attempt ' + run.run_attempt, content,
      });
      return path;
    } catch (error) {
      if (attempt >= 5 || ![409, 422].includes(error.status)) throw error;
      await wait(50 * 2 ** attempt);
    }
  }
}

async function findBaseline(github, repo, base) {
  const { data } = await github.rest.actions.listWorkflowRuns({
    ...repo, workflow_id: 'tests.yml', head_sha: base, status: 'completed', per_page: 20,
  });
  for (const run of data.workflow_runs) {
    if (run.conclusion !== 'success' || !['push', 'workflow_dispatch'].includes(run.event)) continue;
    try {
      const { data: file } = await github.rest.repos.getContent({
        ...repo, ref: HISTORY, path: 'runs/' + run.id + '/' + run.run_attempt + '.json',
      });
      const archive = JSON.parse(Buffer.from(file.content, 'base64').toString('utf8'));
      if (archive.schema_version === 1 && archive.workflow_run?.head_sha === base
          && Object.keys(SUITES).every((suite) => archive.suites?.[suite]?.status === 'pass')) return archive;
    } catch (error) {
      if (error.status !== 404) throw error;
    }
  }
  return null;
}

module.exports = { archiveResults, findBaseline, readReports, summarizeReports };
