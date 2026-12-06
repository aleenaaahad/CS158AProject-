"""Analyze E2: single-flow behavior as the bottleneck buffer varies.

Run from project-cc with:
    python3 analyze_e2.py --bw 50 --rtt-min-ms 20.593

Expected files are in data/e2 and follow this naming convention:
    e2_b<buf>_<algo>_t<trial>.json
    e2_b<buf>_<algo>_t<trial>_ss.txt

The measured queueing delay is smoothed RTT minus the empty-queue RTT_min.
The reported peak is the maximum post-slow-start measured delay. The predicted
peak is B/C = buf * RTT_min.
"""

import argparse
from pathlib import Path
import statistics as st
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


ALGOS = ('reno', 'cubic', 'bbr')
BUFS = ('0.1', '1', '4')
TRIALS = range(1, 6)
SKIP = 5.0
COLORS = {'reno': '#2876b8', 'cubic': '#e1812c', 'bbr': '#23916b'}


def mean_std(values):
    if len(values) < 2:
        return values[0], 0.0
    return st.mean(values), st.stdev(values)


def trial_path(project, buf, algo, trial):
    return project / 'data' / 'e2' / f'e2_b{buf}_{algo}_t{trial}'


def analyze_trial(stem, algo, rtt_min_ms, bw_mbps):
    from parse import parse_iperf, parse_ss

    flow = parse_iperf(str(stem) + '.json')
    if len(flow['intervals']) != 120:
        raise ValueError(f'{stem}: expected 120 throughput intervals')

    rows = [row for row in parse_ss(str(stem) + '_ss.txt')
            if row['t'] >= SKIP and row['algo'] == algo
            and row['rtt'] is not None]
    if not rows:
        raise ValueError(f'{stem}: no post-slow-start {algo} RTT samples')

    # Keep the measured difference: clipping negative samples would bias the
    # average upward when ping and TCP RTT estimates differ slightly.
    queue_delays = [row['rtt'] - rtt_min_ms for row in rows]
    return {
        'throughput': flow['steady_mbps'],
        'utilization': flow['steady_mbps'] / bw_mbps,
        'queue_avg_ms': st.mean(queue_delays),
        'queue_peak_ms': max(queue_delays),
        'rtt_avg_ms': st.mean(row['rtt'] for row in rows),
    }


def plot_summary(stats, out, rtt_min_ms):
    labels = [f'{buf}×BDP' for buf in BUFS]
    x = list(range(len(BUFS)))
    width = 0.24

    fig, (left, right) = plt.subplots(1, 2, figsize=(12, 4.8))
    for i, algo in enumerate(ALGOS):
        offsets = [value + (i - 1) * width for value in x]
        avg = [stats[(buf, algo)]['queue_avg_ms'][0] for buf in BUFS]
        peak = [stats[(buf, algo)]['queue_peak_ms'][0] for buf in BUFS]
        avg_err = [stats[(buf, algo)]['queue_avg_ms'][1] for buf in BUFS]
        peak_err = [stats[(buf, algo)]['queue_peak_ms'][1] for buf in BUFS]
        left.bar(offsets, avg, width, yerr=avg_err, capsize=3,
                 color=COLORS[algo], alpha=0.55,
                 label=f'{algo.upper()} average')
        left.errorbar(offsets, peak, yerr=peak_err, capsize=3,
                  fmt='o--', color=COLORS[algo], linewidth=1,
                  label=f'{algo.upper()} peak')

    predicted = [float(buf) * rtt_min_ms for buf in BUFS]
    left.plot(x, predicted, 'k:', linewidth=1.5, label='Predicted peak B/C')
    left.set_xticks(x)
    left.set_xticklabels(labels)
    left.set_xlabel('Bottleneck buffer B')
    left.set_ylabel('Queueing delay (ms)')
    left.set_title('E2: queueing delay')
    left.legend(fontsize=8, ncol=2, loc='upper left')

    for i, algo in enumerate(ALGOS):
        offsets = [value + (i - 1) * width for value in x]
        util = [stats[(buf, algo)]['utilization'][0] for buf in BUFS]
        errors = [stats[(buf, algo)]['utilization'][1] for buf in BUFS]
        right.bar(offsets, util, width, yerr=errors, capsize=3,
                  color=COLORS[algo], label=algo.upper())
    right.axhline(1.0, color='gray', linestyle=':', linewidth=1)
    right.set_xticks(x)
    right.set_xticklabels(labels)
    right.set_ylim(0, 1.08)
    right.set_xlabel('Bottleneck buffer B')
    right.set_ylabel('Link utilization U = x / C')
    right.set_title('E2: utilization')
    right.legend()

    out.mkdir(parents=True, exist_ok=True)
    path = out / 'e2_buffer_tradeoff.png'
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    print(f'Saved {path}')


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--project', type=Path,
                     default=Path(__file__).resolve().parent)
    cli.add_argument('--out', type=Path, default=None)
    cli.add_argument('--bw', type=float, default=50.0,
                     help='bottleneck capacity C in Mbps')
    cli.add_argument('--rtt-min-ms', type=float, required=True,
                     help='empty-queue RTT_min from ping, in milliseconds')
    args = cli.parse_args()
    if args.bw <= 0 or args.rtt_min_ms <= 0:
        cli.error('--bw and --rtt-min-ms must be positive')
    project = args.project.resolve()
    out = args.out.resolve() if args.out else project / 'plots'
    sys.path.insert(0, str(project))

    stats = {}
    print('E2: mean ± standard deviation over 5 trials')
    print(f'Measured ping baseline: {args.rtt_min_ms:.3f} ms')
    print('buffer  algo   queue avg ms   queue peak ms   predicted peak ms   U')
    for buf in BUFS:
        for algo in ALGOS:
            trials = [analyze_trial(trial_path(project, buf, algo, t), algo,
                                    args.rtt_min_ms, args.bw)
                      for t in TRIALS]
            stats[(buf, algo)] = {
                key: mean_std([trial[key] for trial in trials])
                for key in ('throughput', 'utilization', 'queue_avg_ms',
                            'queue_peak_ms', 'rtt_avg_ms')
            }
            s = stats[(buf, algo)]
            predicted = float(buf) * args.rtt_min_ms
            print(f'{buf:>5s}   {algo:5s}  '
                  f'{s["queue_avg_ms"][0]:6.2f} ± {s["queue_avg_ms"][1]:5.2f}  '
                  f'{s["queue_peak_ms"][0]:7.2f} ± {s["queue_peak_ms"][1]:5.2f}  '
                  f'{predicted:9.2f}          '
                  f'{s["utilization"][0]:.3f} ± {s["utilization"][1]:.3f}')

    plot_summary(stats, out, args.rtt_min_ms)


if __name__ == '__main__':
    main()
