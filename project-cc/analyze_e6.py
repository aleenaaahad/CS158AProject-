"""Analyze E6: does random loss flip E4's deep-buffer winner (CUBIC -> BBR)?

Usage (run from project-cc/):
    python3 analyze_e6.py

Reads data/e6/e6_l<loss>_bbrcubic_t<n>_snd0/1 (BBR on snd0, CUBIC on snd1,
--buf 4) and uses data/e4/e4_b4_bbrcubic_* as the 0% loss point.
Prints a mean ± std table and saves plots/e6_loss_flip.png.
"""

import statistics as st

import matplotlib
matplotlib.use('Agg')          # save PNG files; no window needed
import matplotlib.pyplot as plt

from analyze import TRIALS, SKIP, mean_std, steady, save
from parse import parse_ss

LOSSES = ['0.01', '0.02', '0.05', '0.1', '1']   # --loss values, in percent
C = 50                         # bottleneck capacity, Mbps (--bw)
MSS = 1448                     # bytes, from the mss: field in the ss samples


def avg_rtt_s(path):
    """Average smoothed RTT (seconds) after slow start, from an ss file."""
    rtts = [row['rtt'] for row in parse_ss(path) if row['t'] >= SKIP]
    return sum(rtts) / len(rtts) / 1000


def mathis(rtt_s, p):
    """Mathis model throughput (Mbps), capped at the link capacity C."""
    return min(C, MSS * 8 / rtt_s * (3 / (2 * p)) ** 0.5 / 1e6)


def summarize(prefix, p=None):
    """Mean ± std of BBR, CUBIC, BBR share (and Mathis for CUBIC) over 5 trials."""
    bbr, cubic, share, model = [], [], [], []
    for t in TRIALS:
        f = f'{prefix}_t{t}'
        x0, x1 = steady(f + '_snd0.json'), steady(f + '_snd1.json')
        bbr.append(x0)
        cubic.append(x1)
        share.append(x0 / (x0 + x1))
        if p is not None:
            model.append(mathis(avg_rtt_s(f + '_snd1_ss.txt'), p))
    out = {'bbr': mean_std(bbr), 'cubic': mean_std(cubic), 'share': mean_std(share)}
    if model:
        out['mathis'] = st.mean(model)
    return out


def main():
    base = summarize('data/e4/e4_b4_bbrcubic')            # 0% loss (from E4)
    rows = [summarize(f'data/e6/e6_l{loss}_bbrcubic', float(loss) / 100)
            for loss in LOSSES]

    print('E6: BBR (snd0) vs CUBIC (snd1), --buf 4 (mean ± std, 5 trials)')
    print(f'  loss  0%   BBR {base["bbr"][0]:5.1f} ± {base["bbr"][1]:.1f}   '
          f'CUBIC {base["cubic"][0]:5.1f} ± {base["cubic"][1]:.1f}   '
          f'BBR share {base["share"][0]:.2f} ± {base["share"][1]:.2f}   (E4)')
    for loss, r in zip(LOSSES, rows):
        print(f'  loss {loss:>4}% BBR {r["bbr"][0]:5.1f} ± {r["bbr"][1]:.1f}   '
              f'CUBIC {r["cubic"][0]:5.1f} ± {r["cubic"][1]:.1f}   '
              f'BBR share {r["share"][0]:.2f} ± {r["share"][1]:.2f}   '
              f'Mathis {r["mathis"]:5.1f}')
    plot(base, rows)


def plot(base, rows):
    """Left: each flow's throughput vs loss. Right: BBR's share vs loss."""
    xs = [float(loss) for loss in LOSSES]
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.5))

    for key, label, color in [('bbr', 'BBR (snd0)', 'C0'), ('cubic', 'CUBIC (snd1)', 'C1')]:
        left.errorbar(xs, [r[key][0] for r in rows], yerr=[r[key][1] for r in rows],
                      marker='o', capsize=4, color=color, label=label)
        left.axhline(base[key][0], color=color, linestyle=':', linewidth=1)
    left.plot(xs, [r['mathis'] for r in rows], 'k--', marker='x',
              label='Mathis prediction (CUBIC)')
    left.set_xscale('log')
    left.set_xticks(xs, LOSSES)
    left.minorticks_off()
    left.set_ylim(0, C)
    left.set_xlabel('Random loss rate (%, log scale)')
    left.set_ylabel('Steady-state throughput (Mbps)')
    left.set_title('E6: throughput vs loss (dotted = 0% loss, from E4)')
    left.legend(fontsize=8)

    right.errorbar(xs, [r['share'][0] for r in rows], yerr=[r['share'][1] for r in rows],
                   marker='o', capsize=4, color='C0', label='BBR share')
    right.axhline(0.5, color='gray', linestyle=':', linewidth=1, label='Equal split')
    right.axhline(base['share'][0], color='C0', linestyle='--', linewidth=1,
                  label=f'0% loss (E4): {base["share"][0]:.2f}')
    right.set_xscale('log')
    right.set_xticks(xs, LOSSES)
    right.minorticks_off()
    right.set_ylim(0, 1)
    right.set_xlabel('Random loss rate (%, log scale)')
    right.set_ylabel('BBR throughput share x0 / (x0 + x1)')
    right.set_title('E6: BBR share vs loss (mean ± std, 5 trials)')
    right.legend(fontsize=8, loc='lower right')
    save(fig, 'e6_loss_flip.png')


if __name__ == '__main__':
    main()
