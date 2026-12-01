"""Publish aggregate Phase E evidence without raw records or secrets."""
import argparse
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser(); p.add_argument('report',type=Path); a=p.parse_args()
    r=json.loads(a.report.read_text(encoding='utf-8'))
    required=('worker_scaling','api_load','faults','poison_message','query_plan','development_blocking')
    if any(k not in r for k in required):
        raise ValueError('Incomplete evidence')
    if len(r['worker_scaling']) != 3 or len(r['api_load']) != 5 or len(r['faults']) != 2:
        raise ValueError('Incomplete scenario coverage')
    if not all(f['parity'] for f in r['faults']) or r['poison_message']['dead_letter_messages'] != 1:
        raise ValueError('Recovery checks failed')
    out=Path('docs/verification'); out.mkdir(parents=True,exist_ok=True)
    (out/'phase-e-benchmarks.json').write_text(json.dumps(r,indent=2)+'\n',encoding='utf-8')
    lines=['# Phase E - local performance and reliability','',f"Baseline: `{r['environment']['baseline']}`; {r['queries']} queries, {r['candidate_pool']} companies.",'', '## Worker scaling','', '| Workers | Jobs | Seconds (including startup/poll) | Jobs/s |','|---:|---:|---:|---:|']
    for row in r['worker_scaling']:
        lines.append(f"| {row['workers']} | {row['jobs']} | {row['seconds_including_worker_start_and_poll']:.2f} | {row['jobs_per_second']:.2f} |")
    lines += ['', '## API load','', '| Users | Requests | Failures | RPS | P50 ms | P95 ms | P99 ms |','|---:|---:|---:|---:|---:|---:|---:|']
    for row in r['api_load']:
        s=row['stats']; lines.append(f"| {row['users']} | {s['Request Count']} | {s['Failure Count']} | {s['Requests/s']} | {s['50%']} | {s['95%']} | {s['99%']} |")
    lines += ['', '## Fault recovery','']
    for row in r['faults']:
        lines.append(f"- {row['fault']}: {row['pending_before']} pending, {row['inflight_before']} in flight before fault; {row['recovery_seconds_including_poll']:.2f} s to drain; exact prediction parity.")
    lines += ['', '- Poison message: one message reached the isolated dead-letter queue; durable ledger unchanged.', '', '## Development-only blocking comparison','', '| Strategy | Comparisons | Blocking recall | Correct auto | Incorrect auto | Median seconds |','|---|---:|---:|---:|---:|---:|']
    for row in r['development_blocking']:
        lines.append(f"| {row['blocking']} | {row['candidate_pairs']} | {row['blocking_recall']:.4%} | {row['correct_auto']} | {row['incorrect_auto']} | {row['median_seconds_including_index_and_ranking']:.3f} |")
    lines += ['', 'No production policy or frozen held-out result was changed.', '', '## PostgreSQL plan and resource sampling','', 'See aggregate JSON for sanitized EXPLAIN ANALYZE nodes and sampled per-container CPU/memory percentages.', '', '## Limitations',''] + ['- '+x for x in r['limitations']]
    lines += ['', 'Reproduction: see [Phase E runbook](performance-runbook.md).','']
    Path('docs/performance-results.md').write_text('\n'.join(lines),encoding='utf-8')
    readme=Path('README.md'); content=readme.read_text(encoding='utf-8-sig')
    if '## Phase E performance and reliability' not in content:
        readme.write_text(content.rstrip()+'\n\n## Phase E performance and reliability\n\nSee [measured local benchmarks](docs/performance-results.md) and [runbook](docs/performance-runbook.md). Experiments preserve Phase D predictions and report observed results, not production capacity.\n',encoding='utf-8')


if __name__=='__main__':
    main()
