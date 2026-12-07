"""E7: our toy UDP flow vs CUBIC. Prints a table and saves the plot.

Usage (run from project-cc/):
    python3 analyze_e7.py

Reads data/e7/: for the toy flow, _snd0.json (throughput) and _snd0.csv
(window and RTT over time); for CUBIC, _snd1.json and _snd1_ss.txt.
Saves plots/e7_toy_vs_cubic.png.
"""

import csv

import matplotlib
matplotlib.use('Agg')          # save the plot to a file, no window
import matplotlib.pyplot as plt

from analyze import TRIALS, SKIP, mean_std, steady, jain, avg_rtt, save
from parse import parse_iperf

CONFIGS = [('aimd', 'AIMD only'), ('aimddelay', 'AIMD + delay signal')]
RUN = 60                       # seconds each flow runs


def toy_throughput(path):
    """Toy's average Mbps from 5 s to 60 s (skips the start and the last partial bit)."""
    values = [mbps for start, mbps in parse_iperf(path)['intervals'] if SKIP <= start < RUN]
    return sum(values) / len(values)


def read_log(path):
    """The toy sender's log (window, RTT, losses over time)."""
    with open(path) as f:
        return [{k: float(v) for k, v in row.items()} for row in csv.DictReader(f)]


def toy_rtt_and_losses(path):
    """Toy's average RTT (ms) after the first 5 s, and how many packets it lost."""
    rows = read_log(path)
    rtts = [r['srtt_ms'] for r in rows if r['t'] >= SKIP]
    return sum(rtts) / len(rtts), rows[-1]['losses']


def summarize(config):
    """Mean ± std over the 5 trials of one config."""
    toy, cubic, share, j, toy_rtt, cubic_rtt, losses = ([] for _ in range(7))
    for t in TRIALS:
        p = f'data/e7/e7_b1_{config}_t{t}'
        x0 = toy_throughput(p + '_snd0.json')
        x1 = steady(p + '_snd1.json')
        rtt, lost = toy_rtt_and_losses(p + '_snd0.csv')
        toy.append(x0)
        cubic.append(x1)
        share.append(x0 / (x0 + x1))
        j.append(jain([x0, x1]))
        toy_rtt.append(rtt)
        cubic_rtt.append(avg_rtt(p + '_snd1_ss.txt'))
        losses.append(lost)
    return {'toy': mean_std(toy), 'cubic': mean_std(cubic), 'share': mean_std(share),
            'jain': mean_std(j), 'toy_rtt': mean_std(toy_rtt),
            'cubic_rtt': mean_std(cubic_rtt), 'losses': mean_std(losses)}


def main():
    print('E7: toy UDP flow (snd0) vs CUBIC (snd1), --bw 50 --buf 1 (mean ± std, 5 trials)')
    results = []
    for config, label in CONFIGS:
        r = summarize(config)
        results.append(r)
        print(f'  {label:20s} toy {r["toy"][0]:4.2f} ± {r["toy"][1]:.2f} Mbps | '
              f'CUBIC {r["cubic"][0]:4.2f} ± {r["cubic"][1]:.2f} Mbps | '
              f'toy share {r["share"][0]:.2f} ± {r["share"][1]:.2f} | '
              f'J {r["jain"][0]:.2f} | toy RTT {r["toy_rtt"][0]:.1f} ms | '
              f'CUBIC RTT {r["cubic_rtt"][0]:.1f} ms | toy losses {r["losses"][0]:.0f}')
    plot(results)


def plot(results):
    """Left: each flow's throughput. Right: the toy's window over time (trial 1)."""
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.5))
    xs = list(range(len(CONFIGS)))
    w = 0.35
    left.bar([x - w / 2 for x in xs], [r['toy'][0] for r in results], w,
             yerr=[r['toy'][1] for r in results], capsize=4, label='Toy UDP flow (snd0)')
    left.bar([x + w / 2 for x in xs], [r['cubic'][0] for r in results], w,
             yerr=[r['cubic'][1] for r in results], capsize=4, label='CUBIC (snd1)')
    left.set_xticks(xs)
    left.set_xticklabels([label for _, label in CONFIGS])
    left.set_xlabel('Toy congestion control')
    left.set_ylabel('Steady-state throughput (Mbps)')
    left.set_title('E7: toy vs CUBIC (mean ± std, 5 trials)')
    left.legend()

    for config, label in CONFIGS:
        rows = read_log(f'data/e7/e7_b1_{config}_t1_snd0.csv')
        right.plot([r['t'] for r in rows], [r['cwnd'] for r in rows], label=label)
    right.set_xlabel('Time (s)')
    right.set_ylabel('Toy cwnd (packets)')
    right.set_title('E7: toy window over time, against CUBIC (trial 1)')
    right.legend()
    save(fig, 'e7_toy_vs_cubic.png')


if __name__ == '__main__':
    main()
