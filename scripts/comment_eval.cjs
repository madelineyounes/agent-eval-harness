const { execFileSync } = require('node:child_process');
const { findBaseline } = require('./archive_eval.cjs');

const MARKER = /^<!-- agent-eval-results (\d+) (\d+) -->/;
const STATUSES = { pass: 'Pass', fail: 'Fail', error: 'Error', missing: 'Missing', unavailable: 'Unavailable' };

function countDisplay(counts, showRate = false) {
  const { pass, fail, error } = counts || {};
  if (pass == null || fail == null || error == null) return '-';
  const completed = pass + fail;
  if (!showRate) return completed + '/' + (completed + error);
  return completed ? ((pass / completed) * 100).toFixed(1) + '% (' + pass + '/' + completed + ')' : '-';
}

function delta(value, scale, suffix, digits) {
  return value == null ? '-' : (value > 0 ? '+' : '') + (value * scale).toFixed(digits) + suffix;
}

function formatResults(run, suites, baseline, repositoryUrl, artifactId) {
  const python = process.platform === 'win32' ? 'python' : 'python3';
  const comparisons = JSON.parse(execFileSync(python, ['-c', [
    'import json, sys',
    'from agent_eval.dashboard import compare_archive_suites',
    'print(json.dumps(compare_archive_suites(*json.load(sys.stdin))))',
  ].join('\n')], { input: JSON.stringify([suites, baseline || {}]), encoding: 'utf8' }));

  const lines = [
    '<!-- agent-eval-results ' + run.run_number + ' ' + run.run_attempt + ' -->',
    '### Pomona evaluation results',
    '',
    '| Suite | Result | Completed cases |',
    '| --- | --- | ---: |',
  ];
  for (const [name, suite] of Object.entries(suites)) {
    lines.push('| ' + name + ' | ' + STATUSES[suite.status] + ' | ' + countDisplay(suite.counts) + ' |');
  }
  const metrics = [];
  for (const [name, suite] of Object.entries(suites)) {
    for (const [metric, result] of Object.entries(suite.metrics || {})) {
      const [change, passDelta, meanDelta] = comparisons[name][metric];
      const mean = result.mean_score == null ? '-' : result.mean_score.toFixed(3) + ' (n=' + result.score_count + ')';
      metrics.push('| ' + [name, metric, countDisplay(result.counts, true), change,
        delta(passDelta, 100, ' pp', 1), mean, delta(meanDelta, 1, '', 3)].join(' | ') + ' |');
    }
  }
  if (metrics.length) {
    lines.push('', '| Suite | Metric | Pass rate | Baseline comparison | Pass-rate delta | Mean score | Mean delta |',
      '| --- | --- | ---: | --- | ---: | ---: | ---: |', ...metrics);
  }
  const runUrl = repositoryUrl + '/actions/runs/' + run.id;
  const links = ['[Actions run](' + runUrl + '/attempts/' + run.run_attempt + ')'];
  if (artifactId) links.push('[Pomona reports and dashboard](' + runUrl + '/artifacts/' + artifactId + ')');
  if (baseline?.workflow_run?.head_sha) {
    links.push('[Base commit](' + repositoryUrl + '/commit/' + baseline.workflow_run.head_sha + ')');
  }
  lines.push('', links.join(' · '));
  return lines.join('\n');
}

async function publishPullRequestResults(github, context, suites) {
  const { repo } = context;
  const { workflow_run: run, repository } = context.payload;
  const runPulls = run.pull_requests || [];
  const candidates = runPulls.length ? runPulls : await github.paginate(github.rest.repos.listPullRequestsAssociatedWithCommit, {
    ...repo, commit_sha: run.head_sha,
  });
  const numbers = new Set(candidates.map((pr) => pr.number));
  for (const number of numbers) {
    const { data: pr } = await github.rest.pulls.get({ ...repo, pull_number: number });
    if (pr.base.repo.full_name !== repository.full_name || pr.base.ref !== repository.default_branch
        || pr.head.sha !== run.head_sha || (pr.head.repo && pr.head.repo.id !== run.head_repository?.id)) continue;
    const comments = await github.paginate(github.rest.issues.listComments, { ...repo, issue_number: number });
    const previous = comments.find((comment) => comment.user?.login === 'github-actions[bot]' && MARKER.test(comment.body));
    if (previous) {
      const [, runNumber, attempt] = previous.body.match(MARKER).map(Number);
      if (runNumber > run.run_number || (runNumber === run.run_number && attempt > run.run_attempt)) continue;
    }

    const base = runPulls.find((entry) => entry.number === number)?.base?.sha;
    const baseline = base ? await findBaseline(github, repo, base) : null;
    const artifactName = 'replay-reports-' + run.run_attempt;
    const artifacts = await github.paginate(github.rest.actions.listWorkflowRunArtifacts, {
      ...repo, run_id: run.id, name: artifactName,
    });
    const artifact = artifacts.find((item) => item.name === artifactName && !item.expired);
    const repositoryUrl = (context.serverUrl || 'https://github.com') + '/' + repository.full_name;
    const body = formatResults(run, suites, baseline, repositoryUrl, artifact?.id);
    const { data: current } = await github.rest.pulls.get({ ...repo, pull_number: number });
    if (current.head.sha !== run.head_sha) continue;
    if (!previous) {
      await github.rest.issues.createComment({ ...repo, issue_number: number, body });
    } else if (previous.body !== body) {
      await github.rest.issues.updateComment({ ...repo, comment_id: previous.id, body });
    }
  }
}

module.exports = { formatResults, publishPullRequestResults };
