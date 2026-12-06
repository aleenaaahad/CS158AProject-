## E3. Two flows, same algorithm, different RTTs

**What we test:** two flows share the bottleneck, one with a short RTT (20 ms) and one with a long RTT (80 ms). Which one gets more bandwidth, and does it depend on the algorithm?

### How to run

```bash
# 1. Start the network: snd0 gets 10 ms each way (20 ms RTT), snd1 gets 40 ms (80 ms RTT)
sudo python3 dumbbell.py --bw 50 --delay 10ms --delay1 40ms --buf 1

# 2. In a second terminal, write the trial commands (5 trials per algorithm)
python3 gen_trials.py e3_d40_reno  reno  reno  1 5 > e3_d40_reno.txt
python3 gen_trials.py e3_d40_cubic cubic cubic 1 5 > e3_d40_cubic.txt
python3 gen_trials.py e3_d40_bbr   bbr   bbr   1 5 > e3_d40_bbr.txt

# 3. At the mininet> prompt, run them
mininet> source e3_d40_reno.txt
mininet> source e3_d40_cubic.txt
mininet> source e3_d40_bbr.txt
```

`gen_trials.py` only writes the handout's commands for us (one `ss` sampler per sender, both iperf3 flows, then a 10 s wait), so every trial is started the same way and the file names are always correct. Raw data is in `data/e3/`.

### Results (mean ± std over 5 trials)

| Algorithm | x0 / x1 (throughput ratio) | RTT1 / RTT0 (measured) | (RTT1 / RTT0)² |
| --- | --- | --- | --- |
| Reno | 3.45 ± 0.88 | 2.96 ± 0.02 | 8.79 |
| CUBIC | 1.66 ± 0.37 | 2.75 ± 0.01 | 7.57 |
| BBR | 1.00 ± 0.03 | 2.54 ± 0.01 | 6.45 |

In every trial the two flows together used the whole link (47–48 Mbps).

![E3 ratios](plots/e3_ratios.png)

![E3 Jain's index over time](plots/e3_jain.png)

### Explanation

**Why the RTT ratio is below 4.** We configured 20 ms and 80 ms (4×), but both flows wait in the same bottleneck queue, which adds the same delay to both RTTs. For Reno that is about 10 ms, so the RTTs become ~30 and ~90 ms, a ratio of ~3. The more queue an algorithm keeps, the smaller the ratio, which is why the orange bars get shorter from Reno to BBR. This is why we used the measured RTTs (average `rtt` from the `ss` samples) and not the configured ones.

**Reno.** Reno adds one packet to cwnd per RTT and halves it on a loss. The short flow gets about 3× more RTTs per second, so it grows about 3× faster and recovers faster after every loss. It got about 3.5× more bandwidth, close to the simple model (x0 / x1 = RTT1 / RTT0) and far from the squared version (8.79). The 3.45 is a bit above 2.96, but Reno's error bar is large and includes 2.96, so the difference could be trial-to-trial noise. Reno's Jain's index stays around 0.75–0.80 the whole run and has the widest band: Reno halves cwnd on every loss, and losses happen at random moments, so some trials favor the short flow much more than others (x0 / x1 ranged from 2.40 to 4.79).

**CUBIC.** CUBIC grows cwnd based on the time since the last loss, not per RTT, so both flows grow at a similar pace. That removes most of Reno's advantage for the short flow (1.66 instead of 3.45). It is still not equal because throughput ≈ cwnd / RTT: with the same cwnd, the long flow delivers less per second. In the Jain plot, CUBIC starts unfair (~0.72) because in slow start cwnd doubles every RTT, so the short flow doubles about 3× as often and grabs the link first. After slow start, CUBIC's time-based growth lets the long flow catch up, and J levels off around 0.95 after about 25 s.

**BBR.** BBR does not grow cwnd per RTT or react to loss. It sends at a rate based on its estimate of the bottleneck bandwidth, so the long RTT does not slow it down. Both flows got almost exactly equal shares (1.00 ± 0.03), and J stays near 1.0 from about 10 s on, with a very thin band.

**Deviation: BBR had the most queueing.** BBR is supposed to keep the queue near empty, but in E3 it had the highest queueing delay (~19 ms, vs ~14 ms for CUBIC and ~10 ms for Reno). Our understanding is that with two BBR flows, each flow's bandwidth estimate also includes room the other flow is using, so together they keep extra data in flight, which sits in the queue. This assumption of BBR's model (one flow, alone on the path) does not hold here.

**Note:** CUBIC trial 1 was rerun. In the first run, snd1's iperf3 stopped after 1.5 s (`control socket has closed unexpectedly`), so snd0 ran mostly alone. We deleted that trial's JSON files and ran it again.

## E4. BBR vs CUBIC

**What we test:** one BBR flow (snd0) and one CUBIC flow (snd1) share the bottleneck with the same RTT (20 ms). Who gets more bandwidth, and does the buffer size change the winner?

### How to run

```bash
# Write the trial commands once (BBR on snd0, CUBIC on snd1)
python3 gen_trials.py e4_b0.1_bbrcubic bbr cubic 1 5 > e4_b0.1.txt
python3 gen_trials.py e4_b1_bbrcubic   bbr cubic 1 5 > e4_b1.txt
python3 gen_trials.py e4_b4_bbrcubic   bbr cubic 1 5 > e4_b4.txt

# Then, for each buffer size, start the network and run its batch
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 0.1    # then: mininet> source e4_b0.1.txt
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1      # then: mininet> source e4_b1.txt
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 4      # then: mininet> source e4_b4.txt
```

Type `exit` between buffer sizes, since the buffer is set when the network starts. The handout does not say how to name mixed-algorithm runs, so we used `bbrcubic` as the algorithm part of the file name. Raw data is in `data/e4/`.

### Results (mean ± std over 5 trials)

| Buffer | BBR (Mbps) | CUBIC (Mbps) | BBR share | Jain's J |
| --- | --- | --- | --- | --- |
| 0.1 × BDP (8 packets) | 44.5 ± 0.6 | 1.6 ± 0.1 | 0.966 ± 0.002 | 0.535 ± 0.002 |
| 1 × BDP (83 packets) | 41.8 ± 0.2 | 5.1 ± 0.1 | 0.891 ± 0.003 | 0.621 ± 0.004 |
| 4 × BDP (333 packets) | 19.5 ± 2.1 | 28.8 ± 2.0 | 0.403 ± 0.044 | 0.959 ± 0.027 |

![E4 share and Jain's index](plots/e4_share_jain.png)

### Explanation

The key difference: **CUBIC cuts its cwnd every time it loses a packet, and BBR ignores losses** and keeps sending at the rate it measured for the bottleneck.

**Small buffer (0.1 × BDP): BBR wins (~97%).** With only 8 packets of buffer, losses happen constantly. CUBIC keeps backing off and never gets to grow, while BBR keeps the link full. Jain's index is 0.535, close to 0.5 ("one flow takes everything").

**Medium buffer (1 × BDP): BBR still wins (~89%).** CUBIC gets about 3× more than with the small buffer, but BBR still dominates. Our explanation is that BBR allows up to about 2 × BDP in flight, so BBR alone can keep most of an 83-packet queue full. CUBIC still sees frequent losses and keeps backing off.

**Big buffer (4 × BDP): CUBIC wins (~60%).** Now the queue is much bigger than what BBR keeps in it, so losses are rare. CUBIC keeps growing and fills the large queue with its own packets, and BBR's packets wait behind them. This matches the handout's expectation that CUBIC can win with deep buffers. This is also the fairest case (J ≈ 0.96), and the trials varied more (BBR share 0.37 to 0.47), because with a big queue the two flows go back and forth more over time.

**In one sentence:** with a small buffer, whoever ignores losses wins (BBR); with a big buffer, whoever fills the queue wins (CUBIC).

### Regenerating the plots

```bash
sudo apt install python3-matplotlib   # once
python3 analyze.py                    # prints the E3 and E4 tables and saves plots/*.png
```

`parse.py` reads the raw files (`parse_ss` for the `ss` samples, keeping the connection with the larger `bytes_acked`; `parse_iperf` for the JSON, with steady-state throughput = average of intervals starting at 5 s or later). `analyze.py` uses it to compute mean ± std over the 5 trials, Jain's index over a sliding 5 s window, and the plots.

## E2. Vary B / BDP

**What we test:** repeat E1's single-flow Reno, CUBIC, and BBR trials with
`B = 0.1`, `1`, and `4 × BDP`. The trade-off is queueing delay versus link
utilization. Each configuration has five 60 s trials. The environment is the
Ubuntu Multipass VM `cc` (2 vCPUs, 4 GB RAM), kernel `7.0.0-43-generic`,
iperf3 3.20, Mininet, and Open vSwitch.

### How to run

Inside the VM, start from `project-cc/`. Use a fresh output directory when
repeating the experiment, since iperf3 appends to existing JSON log files.

```bash
sudo modprobe tcp_bbr
mkdir -p data/e2
cd data/e2
sudo python3 ../../dumbbell.py --bw 50 --delay 10ms --buf 0.1
```

If using the original VM layout instead, the script is `/home/ubuntu/dumbbell.py`
and the output directory is `/home/ubuntu/data/e2`.

At the Mininet prompt, check the empty-path RTT before traffic, then run the
following as two separate commands (do not type the `mininet>` prompt):

```text
snd0 ping -c 10 10.0.0.101
snd0 bash -lc 'for algo in reno cubic bbr; do for t in 1 2 3 4 5; do name=e2_b0.1_${algo}_t${t}; if [ -e "${name}.json" ] || [ -e "${name}_ss.txt" ]; then echo "Existing trial: $name; use a fresh output directory"; exit 1; fi; timeout 65 sh -c "while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done" > "${name}_ss.txt" & iperf3 -c 10.0.0.101 -C "$algo" -t 60 -i 0.5 -J --logfile "${name}.json"; sleep 10; done; done'
```

Wait for the prompt to return (about 17.5 minutes for all 15 trials), then type
`exit`. Restart the topology with `--buf 1` and then `--buf 4`, replacing
`e2_b0.1_` in the loop with `e2_b1_` and `e2_b4_` respectively. Monitor CPU
with `top` in another VM shell; lower the rate and rerun if a core saturates.
The 45 trials produce 90 files in `data/e2/`.

From `project-cc/`, regenerate the table and plot:

```bash
python3 analyze_e2.py --bw 50 --rtt-min-ms 20.593
```

### Measurements and predictions

The original validation ping measured a minimum RTT of **20.593 ms**; the
recovered transcript is in [data/validation_ping.txt](data/validation_ping.txt).
We reuse this historical empty-path baseline because the topology has the same
capacity and propagation delay. No separate per-buffer E2 ping log was saved,
so changes in VM timing between validation and E2 remain a limitation.

Measured excess RTT is `rtt - 20.593 ms`. Small negative differences are retained
rather than clipped, to avoid biasing averages upward; they reflect measurement
or timing differences, not negative physical queueing delay. `ss` reports
smoothed TCP RTT, so this is an estimate of queueing delay.

Using the assignment's `buf × RTT_min` approximation gives predicted peaks of
**2.06, 20.59, and 82.37 ms**. The topology actually sizes buffers using the
configured 20 ms RTT and rounds them to 8, 83, and 333 packets. Their direct
`B/C` estimates at 1500 bytes per packet are 1.92, 19.92, and 79.92 ms; this
small difference is distinct from the much larger observed peak excursions.

The analyzer skips the first 5 s of recorder samples for RTT statistics and
iperf3 intervals starting before 5 s for throughput. For each trial it computes
the average and maximum excess RTT and `U = steady_mbps / 50`. The table reports
mean ± sample standard deviation over five trials; "peak" is the mean of the
five trial maxima, not a single maximum over all trials.

### Results (mean ± standard deviation over 5 trials)

| Buffer | Algorithm | Average queueing delay (ms) | Peak queueing delay (ms) | Predicted peak (ms) | Utilization U |
| --- | --- | ---: | ---: | ---: | ---: |
| 0.1 × BDP | Reno | 0.16 ± 0.17 | 28.76 ± 20.62 | 2.06 | 0.568 ± 0.134 |
| 0.1 × BDP | CUBIC | 0.39 ± 0.32 | 26.65 ± 11.95 | 2.06 | 0.416 ± 0.180 |
| 0.1 × BDP | BBR | 0.84 ± 0.18 | 35.10 ± 5.45 | 2.06 | 0.858 ± 0.049 |
| 1 × BDP | Reno | 9.32 ± 0.86 | 56.16 ± 46.21 | 20.59 | 0.907 ± 0.081 |
| 1 × BDP | CUBIC | 13.04 ± 1.22 | 52.93 ± 18.66 | 20.59 | 0.951 ± 0.006 |
| 1 × BDP | BBR | 4.78 ± 2.31 | 31.98 ± 9.49 | 20.59 | 0.930 ± 0.006 |
| 4 × BDP | Reno | 56.53 ± 1.45 | 119.69 ± 23.92 | 82.37 | 0.943 ± 0.016 |
| 4 × BDP | CUBIC | 65.10 ± 1.92 | 116.77 ± 32.56 | 82.37 | 0.950 ± 0.007 |
| 4 × BDP | BBR | 18.53 ± 1.34 | 83.09 ± 14.73 | 82.37 | 0.903 ± 0.013 |

![E2 queueing delay and utilization, with one standard deviation error bars](plots/e2_buffer_tradeoff.png)

### Explanation

**Bufferbloat and utilization:** Reno and CUBIC's average excess RTT rises from
below 1 ms at `0.1 × BDP` to about 57 and 65 ms at `4 × BDP`. Their utilization
rises from 0.568 and 0.416 to about 0.95. This supports the expected trade-off:
small buffers limit queueing but loss-based window reductions can leave the
path under-filled; deeper buffers maintain throughput at the cost of delay.
The observed behavior is consistent with this mechanism, although queue
occupancy was not recorded directly.

**BBR:** At buffers 1 and 4, BBR has less average excess RTT than Reno/CUBIC,
but at buffer 4 its average is still 18.53 ms. It also has the highest average
delay of the three algorithms at buffer 0.1. Thus these data do not fully
reproduce the ideal "queue near zero" expectation. BBR's bandwidth probing can
temporarily build a queue; emulation timing and additional queues are possible
contributors, but the logs do not separate their effects.

**Peaks above the model:** For buffer 0.1, measured peaks around 27–35 ms greatly
exceed the approximately 2 ms bottleneck-buffer prediction. The simple model
assumes that this buffer is the only added delay. The measurement includes TCP
RTT estimation, possible other queues, and VM scheduling/timer delays. Sampling
can miss a peak; sampling alone does not explain an excess above the physical
`B/C` prediction. CPU and queue occupancy were not logged, so we cannot assign
the excess to a specific cause. These peaks should not be interpreted as proof
that the configured bottleneck buffer held more than its limit.
