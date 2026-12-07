# TCP Congestion Control Study

Environment: Ubuntu Multipass VM `cc`, 2 vCPUs and 4 GB RAM. The E1 JSON
logs record Linux kernel `7.0.0-43-generic` (x86_64) and iperf3 3.20.
Experiments use Mininet, Open vSwitch, and `ss`. The topology script disables
TSO/GSO/GRO and TCP metrics caching before the trials.

E3, E4, E6, E7 and the validation below ran on a second machine: a MacBook Pro
(M1 Pro) running an Ubuntu 24.04.5 LTS VM in VMware (aarch64), kernel
`7.0.0-42-generic`, 2 vCPUs, 5.8 GiB RAM, iperf3 3.16. Because the host is
Apple Silicon, the handout's idle-priority CPU busy loops ran during every
trial so the VM's timers stayed on time.

## Validation

Validation on the machine used for E3, E4, E6 and E7, with
`sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1`:

| Check | Expected | Measured |
| --- | --- | --- |
| `sh tc qdisc show dev s1-eth1` | htb, netem limit 83 | htb, netem limit 83 |
| `snd0 ping -c 10 10.0.0.101` | about 20 ms, steady | RTT_min 20.054 ms; every reply after the first was 20.1 ms |
| `snd0 iperf3 -c 10.0.0.101 -C cubic -t 30` | 47–48 Mbps (receiver) | 47.4 Mbps |

The first ping reply (40.4 ms) also waits for ARP, so we ignore it. With
`--delay1 40ms` (E3), `snd1 ping` gave RTT_min 80.077 ms, steady at 80.1 ms,
so the second sender's delay is also correct.

**Why 47.4 Mbps and not 50.** Each full packet is 1500 bytes at the IP layer but
carries only 1448 bytes of data: 20 bytes of IP header, 20 bytes of TCP header
and 12 bytes of TCP options (timestamps). The rate limiter counts the whole
frame, including the 14-byte Ethernet header, so the most data that fits is
50 × 1448 / 1514 ≈ 47.8 Mbps. The measured 47.4 Mbps is a 30 s average that
also includes slow start at the beginning and 68 retransmitted packets, which
accounts for the last few tenths of a Mbps.

## E1. Single flow, cwnd(t)

**Setup:** one flow from `snd0` to `rcv0`, 50 Mbps bottleneck, 10 ms one-way
propagation delay (nominal minimum RTT 20 ms), and `--buf 1` (83 packets).
We ran five 60 s trials each for Reno, CUBIC, and BBR.

Earlier E1 validation notes recorded `netem limit 83`, ping RTTs around
21–22 ms after the first reply, and a 30 s CUBIC receiver throughput of
46.8 Mbps. The configured 20 ms RTT is nominal; ping measures additional
processing/timing overhead. Header overhead accounts for part of the gap
between application throughput and 50 Mbps; the logs do not isolate the
remaining emulation overhead.

### Running and reproducing E1

From `project-cc/` inside the VM:

```bash
sudo modprobe tcp_bbr
mkdir -p data/e1
cd data/e1
sudo python3 ../../dumbbell.py --bw 50 --delay 10ms --buf 1
```

Before starting trials, type these commands at the Mininet prompt to validate
the bottleneck queue, empty-path RTT, and baseline throughput:

```text
sh tc qdisc show dev s1-eth1
snd0 ping -c 10 10.0.0.101
snd0 iperf3 -c 10.0.0.101 -C cubic -t 30
```

For one trial (Reno trial 1 shown), enter each command separately and wait
for the prompt to return:

```text
snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > e1_b1_reno_t1_ss.txt &
sh sleep 2
snd0 iperf3 -c 10.0.0.101 -C reno -t 60 -i 0.5 -J --logfile e1_b1_reno_t1.json
sh sleep 5
```

Repeat for `t1` through `t5` for each algorithm, changing both filenames and
`-C reno` to `-C cubic` or `-C bbr`. Use fresh filenames for reruns because
iperf3 appends to existing log files. Type `exit` after the trials. Monitor
CPU usage with `top` in a second VM shell; lower the link rate if a core
saturates.

From `project-cc/`, regenerate both plots and the table with Matplotlib installed:

```bash
python3 analyze_e1.py
```

The 30 raw files are in `data/e1/`. The parser uses actual recorder timestamps
and selects the data socket by the larger `bytes_acked`. Steady-state throughput
averages iperf3 intervals starting at 5 s or later; retransmissions cover the
whole 60 s trial.

### Results

All table values are mean ± sample standard deviation over five trials.

| Algorithm | Steady-state throughput (Mbps) | Retransmissions (packets per trial) |
| --- | ---: | ---: |
| Reno | 45.02 ± 0.84 | 521.2 ± 78.3 |
| CUBIC | 41.45 ± 4.69 | 324.8 ± 21.7 |
| BBR | 45.00 ± 1.13 | 1570.4 ± 487.6 |

![E1 congestion windows, trial 1 for each algorithm](plots/e1_cwnd.png)

The traces show individual trial 1 runs, with time measured from the first
recorder timestamp. The dotted line is the nominal BDP (83 packets).

![E1 throughput, mean plus or minus one standard deviation over five trials](plots/e1_throughput.png)

### Comparison with the models

**Reno:** The trace shows approximately linear increases followed by sharp
reductions, matching AIMD's sawtooth. Uneven loss and recovery events account
for the different tooth heights and depths.

**CUBIC:** Compare the trace with `W(t) = 0.4(t - K)^3 + W_max`, where
`K = (W_max * (1 - 0.7) / 0.4)^(1/3)` and the post-loss target is
`0.7 * W_max`. Frequent backoffs interrupt growth, so the measured trace does
not form one smooth cubic arc. CUBIC has lower mean throughput and greater
trial variation here. The raw logs cannot establish whether VM scheduling
contributed; CPU usage was not recorded during E1.

**BBR:** Deep dips roughly ten seconds apart are consistent with ProbeRTT.
Its higher window between dips is a sending limit, so it does not directly
measure queued or in-flight data. ProbeBW uses pacing-gain cycling, which
cannot be identified conclusively from this cwnd plot alone. BBR sustains
throughput similar to Reno despite more retransmissions; its bandwidth-based
pacing does not apply Reno's halving response to every loss.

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

## E5. Random (non-congestion) loss
**What we test:** Add random loss on the bottleneck with `--loss`, which is in percent, so `p = loss / 100`. Loss applies only to data packets (`s1 → s2`). Start the network once per loss rate, with `--buf 1`:

```bash
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1 --loss 0.01   # p = 0.0001
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1 --loss 0.1    # p = 0.001
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1 --loss 0.5    # p = 0.005
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1 --loss 1      # p = 0.01
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1 --loss 2      # p = 0.02
```

Compare loss-based throughput against the Mathis model:

$$
x \approx \frac{MSS}{RTT} \cdot \sqrt{\frac{3}{2p}}
$$

where `MSS` = 1448 bytes, `RTT` = average RTT from that trial's `ss` samples. Cap the prediction at `C = 50 Mbps` because Mathis predicts more than the link can carry at the smallest `p`. **Note:** Mathis is a model of Reno, so they should be closely comparable.

### How to run:

For each loss rate, run a single-flow trial with `reno`, `cubic` and `bbr`:

```bash
# Reno
mininet> snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > e5_l<loss>_reno_t<trial>_ss.txt &
mininet> snd0 iperf3 -c 10.0.0.101 -C reno -t 60 -i 0.5 -J --logfile e5_l<loss>_reno_t<trial>.json

# CUBIC
mininet> snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > e5_l<loss>_cubic_t<trial>_ss.txt &
mininet> snd0 iperf3 -c 10.0.0.101 -C cubic -t 60 -i 0.5 -J --logfile e5_l<loss>_cubic_t<trial>.json

# BBR
mininet> snd0 timeout 65 sh -c 'while :; do date +%s.%N; ss -tin dst 10.0.0.101:5201; sleep 0.01; done' > e5_l<loss>_bbr_t<trial>_ss.txt &
mininet> snd0 iperf3 -c 10.0.0.101 -C bbr -t 60 -i 0.5 -J --logfile e5_l<loss>_bbr_t<trial>.json
```

### Regenerating the plot

From `project-cc/`:

```bash
# Windows
python plot_e5.py

# Mac/Linux: first change line 7 to DATA_DIR = "data/e5", then
python3 plot_e5.py
```

### Results
**Expected results:** BBR degrades far less than Reno and CUBIC.

**Results:** BBR degrades far less than Reno, CUBIC, and the Mathis model.

![e5 loss vs throughput](plots/e5_loss_vs_throughput.png)

**Limitation:** at 0.01% loss, 9 of the 15 runs (t1, t4 and t5 for all three algorithms) measured about 2 Gbps, which is impossible on a 50 Mbps link, so the network was not set up correctly in those runs. That is why the plot goes above 1000 Mbps at p = 0.0001. The other runs at 0.01% (t2 and t3) and all the other loss rates look normal.

### Explanation

For Reno and CUBIC, throughput drops sharply as `p` increases because both treat every packet loss as congestion and cut `cwnd`.

For BBR, throughput degrades far less because it paces traffic using estimated bottleneck bandwidth and minimum RTT instead of treating every dropped packet as a congestion signal.

## E6. Can a little random loss flip the BBR vs CUBIC winner?

**What we test:** in E4, with a deep buffer (4 × BDP), CUBIC beat BBR (BBR got only 40% of the link). CUBIC treats every lost packet as congestion and backs off, while BBR does not react to loss. So our hypothesis is: **adding a small amount of random loss to that same setup flips the winner back to BBR**. We also used the Mathis model to predict where CUBIC stops being able to hold its share.

### Hypothesis

In E4's deep-buffer setup (4 × BDP), where CUBIC beats BBR, a small amount of
random loss will flip the winner to BBR, because CUBIC backs off on every loss
while BBR does not react to loss.

### Setup

Same as E4's deep-buffer case: `--bw 50 --delay 10ms --buf 4` (20 ms RTT, 333-packet buffer), BBR on snd0, CUBIC on snd1, plus random loss on the bottleneck (data direction only, as in E5). We used five loss rates, 0.01%, 0.02%, 0.05%, 0.1% and 1%, with 5 trials each. E4's `--buf 4` trials are the 0% loss point, since they are the exact same setup without loss.

### How to run

```bash
# Write the trial commands (BBR on snd0, CUBIC on snd1)
python3 gen_trials.py e6_l0.01_bbrcubic bbr cubic 1 5 > e6_l0.01.txt
python3 gen_trials.py e6_l0.02_bbrcubic bbr cubic 1 5 > e6_l0.02.txt
python3 gen_trials.py e6_l0.05_bbrcubic bbr cubic 1 5 > e6_l0.05.txt
python3 gen_trials.py e6_l0.1_bbrcubic  bbr cubic 1 5 > e6_l0.1.txt
python3 gen_trials.py e6_l1_bbrcubic    bbr cubic 1 5 > e6_l1.txt

# For each loss rate, start the network with that loss and run its batch
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 4 --loss 0.01   # then: mininet> source e6_l0.01.txt
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 4 --loss 0.02   # then: mininet> source e6_l0.02.txt
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 4 --loss 0.05   # then: mininet> source e6_l0.05.txt
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 4 --loss 0.1    # then: mininet> source e6_l0.1.txt
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 4 --loss 1      # then: mininet> source e6_l1.txt

# Table and plot
python3 analyze_e6.py
```

The loss is set when the network starts (`--loss`), not by the batch file; the batch file name only labels the results. Raw data is in `data/e6/`.

### Results (mean ± std over 5 trials)

| Loss | BBR (Mbps) | CUBIC (Mbps) | BBR share | Mathis prediction for CUBIC (Mbps) | CUBIC avg RTT (ms) |
| --- | --- | --- | --- | --- | --- |
| 0% (E4) | 19.5 ± 2.1 | 28.8 ± 2.0 | 0.40 ± 0.04 | — | — |
| 0.01% | 22.1 ± 1.2 | 25.7 ± 1.0 | 0.46 ± 0.02 | 20.7 | 68.7 |
| 0.02% | 25.4 ± 1.3 | 22.4 ± 1.4 | 0.53 ± 0.03 | 19.3 | 52.1 |
| 0.05% | 32.3 ± 0.8 | 15.3 ± 0.8 | 0.68 ± 0.02 | 14.5 | 43.9 |
| 0.1% | 36.3 ± 0.3 | 11.1 ± 0.3 | 0.77 ± 0.01 | 10.6 | 42.3 |
| 1% | 42.1 ± 0.3 | 4.7 ± 0.2 | 0.90 ± 0.00 | 5.4 | 26.2 |

The Mathis prediction is x ≈ (MSS / RTT) · √(3 / (2p)), with MSS = 1448 bytes and RTT = CUBIC's average `rtt` from its `ss` samples in that trial, capped at C = 50 Mbps. In every trial the two flows together used almost the whole link (about 47 Mbps).

![E6 loss flip](plots/e6_loss_flip.png)

### Explanation

**The winner flips at about 0.02% loss.** With no loss, CUBIC wins (BBR share 0.40). At 0.01% CUBIC still wins, at 0.02% the split is almost even (0.53), and from 0.05% on BBR clearly wins, reaching 90% at 1% loss. So losing just 1 packet in 5,000 is enough to cancel CUBIC's deep-buffer advantage.

**Why.** In E4, CUBIC won with the deep buffer because it keeps growing its cwnd until the buffer overflows, so the big queue fills with its own packets. With random loss, CUBIC cuts its cwnd (to 70%) every time a packet is lost, even though the link is not congested. The more loss, the more often it cuts, and the less it can grow. Once it cannot fill the queue anymore, its advantage is gone. BBR does not treat loss as a congestion signal: it just resends the lost packet and keeps sending at the rate it measured for the bottleneck, so it takes the space CUBIC gives up.

**Evidence: CUBIC stops filling the buffer.** Two measurements show this:

- CUBIC's average RTT falls from 68.7 ms at 0.01% to 43.9 ms at 0.05% and 26.2 ms at 1%. A lower RTT means less time waiting in the queue, so the queue is emptying as loss rises.
- From 0.1% on, the number of retransmits matches what random loss alone would cause. At 0.1%, BBR resent 175–193 packets and CUBIC 55–60, while the expected random losses (packets sent × p) are about 180 and 55. At 1%: 2173–2326 vs about 2090 for BBR, and 248–269 vs about 235 for CUBIC (slightly higher, since a resent packet can be lost again). So every loss is a random loss, and CUBIC never overflows the buffer anymore. At 0.01%, CUBIC had 28–65 retransmits while random loss alone would cause only about 12, so it was still overflowing the buffer there.

**Once loss limits CUBIC, the Mathis model predicts it well.** From 0.05% on, CUBIC's measured throughput is within 5–13% of the Mathis prediction (15.3 vs 14.5, 11.1 vs 10.6, 4.7 vs 5.4 Mbps). Mathis is a model of Reno, but our understanding is that when loss keeps CUBIC's window small, CUBIC runs in its Reno-friendly mode (described in RFC 9438), where it deliberately behaves like Reno. At low loss the model does not fit: at 0.01% CUBIC got 25.7 Mbps vs 20.7 predicted (+24%), and at 0.02% 22.4 vs 19.3 (+16%). The Mathis model assumes throughput is limited only by random loss, but at these rates CUBIC is still growing large enough to overflow the buffer, so random loss is not the only thing limiting it, and the assumption does not hold.

**Deviation: our predicted crossover was off.** Before running 0.05%, we used Mathis to predict where CUBIC could no longer hold half the link (25 Mbps). Assuming an RTT of about 25 ms (RTT_min plus a small queue), that gave a crossover near 0.05%. The real crossover was lower, about 0.02%, and at 0.05% BBR already had 68%. The assumption that did not hold was the RTT: CUBIC's measured RTT was 44–69 ms, not 25 ms, because the deep buffer held more queued packets than we assumed. In the Mathis model, a longer RTT means less throughput at the same loss rate, so CUBIC hits its limit at a lower loss rate than we predicted.

**Conclusion.** The hypothesis held: a small amount of random loss flips E4's deep-buffer result from CUBIC to BBR, with the crossover at about 0.02%. CUBIC's advantage in deep buffers depends on the buffer being the only source of loss; as soon as random loss limits its window, its throughput drops to what the Mathis model predicts and BBR, which ignores loss, takes the rest of the link.

## E7. Extension: our own congestion control over UDP vs CUBIC

### Hypothesis

A delay-based congestion control (one that slows down when the RTT rises, like TCP Vegas) keeps the queue short and avoids losses when it runs alone, but when it shares the link with CUBIC it keeps backing off and loses most of the bandwidth, because CUBIC fills the queue on purpose.

### How our toy congestion control works (`udp_cc.py`)

UDP has no congestion control, so we wrote our own in Python, in user space:

- The **receiver** sends back an ACK for every packet (it echoes the packet's sequence number and send time) and records how many bytes arrive every 0.5 s, in the same JSON format as iperf3, so `parse.py` reads it.
- The **sender** keeps at most `cwnd` packets in flight and measures the RTT of every ACK.
- **AIMD:** slow start until the first cut, then +1 packet per RTT. A packet counts as lost if 3 newer packets were ACKed (like TCP's 3 duplicate ACKs) or if it waited too long (a timeout). On a loss, cwnd is cut in half, at most once per RTT.
- **Delay signal (optional, `--delay-signal`):** if an RTT is more than 5 ms above the smallest RTT seen, the queue is filling, so cwnd is cut to 85% (at most once per RTT), before any packet is lost.
- It is a toy: lost packets are not resent, since we only test congestion control, not reliability.

### Setup

Same network as E1–E6: `--bw 50 --delay 10ms --buf 1` (20 ms RTT, 83-packet buffer). Our toy flow runs from snd0 to rcv0, and a CUBIC flow (iperf3) runs from snd1 to rcv1 at the same time. Two configs, 5 trials each: AIMD only, and AIMD + delay signal. We also ran each config alone (no CUBIC) once for 30 s as a check. Our Python sender can keep up with 50 Mbps: alone it reached 45.95–48.24 Mbps, close to the most UDP data that fits (about 48.5 Mbps, since each 1442-byte frame carries 1400 bytes).

### How to run

```bash
# Write the trial commands (5 trials per config)
python3 gen_e7.py e7_b1_aimd 1 5 > e7_aimd.txt
python3 gen_e7.py e7_b1_aimddelay 1 5 --delay-signal > e7_aimddelay.txt

# Start the network and run both batches
sudo python3 dumbbell.py --bw 50 --delay 10ms --buf 1
mininet> source e7_aimd.txt
mininet> source e7_aimddelay.txt

# Table and plot
python3 analyze_e7.py
```

`gen_e7.py` reuses the recorder and iperf3 commands from `gen_trials.py`. Each trial starts our receiver on rcv0, an `ss` recorder and a CUBIC flow on snd1, then our sender on snd0 for 60 s. Raw data is in `data/e7/`.

### Results (mean ± std over 5 trials)

| Toy config | Toy (Mbps) | CUBIC (Mbps) | Toy share | Jain's J | Toy avg RTT (ms) | CUBIC avg RTT (ms) | Toy losses |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AIMD only | 22.33 ± 0.73 | 25.73 ± 0.67 | 0.46 ± 0.01 | 0.99 | 33.2 | 33.3 | 232 |
| AIMD + delay signal | 1.70 ± 0.02 | 46.13 ± 0.04 | 0.04 ± 0.00 | 0.54 | 35.5 | 35.4 | 8 |

Check with the toy alone (no CUBIC, one 30 s run each):

| Toy config | Throughput (Mbps) | Avg RTT (ms) | Losses |
| --- | --- | --- | --- |
| AIMD only | 45.95 | 28.5 | 190 |
| AIMD + delay signal | 48.24 | 23.3 | 0 |

![E7 toy vs CUBIC](plots/e7_toy_vs_cubic.png)

### Explanation

**Alone, the delay signal works best.** With no competition, AIMD only fills the queue until it overflows (RTT 28.5 ms, 190 losses in 30 s). The delay signal keeps the queue almost empty (RTT 23.3 ms, only about 3 ms above the 20 ms minimum) with zero losses, and it even gets more throughput (48.24 vs 45.95 Mbps), because it never has to halve its window after a loss.

**AIMD only vs CUBIC: almost fair.** Both react only to loss: they grow until the queue overflows, then back off. So they share the link almost evenly (toy 46%, J = 0.99). CUBIC gets slightly more because after a loss it only cuts its window to 70%, while our AIMD cuts it to 50%.

**AIMD + delay signal vs CUBIC: CUBIC takes 96%.** CUBIC keeps the queue mostly full: its RTT is about 35 ms, so packets wait about 15 ms in a queue that holds at most about 20 ms (83 packets at 50 Mbps). Our toy sees an RTT about 15 ms above its minimum on almost every round trip, so it keeps cutting its window. Backing off cannot empty the queue, because CUBIC refills it, so the toy's RTT stays at about 35 ms whatever it does, and CUBIC takes the space it gives up. The toy lost only 8 packets, compared with 232 for AIMD only: it almost never causes a loss, but it still loses the bandwidth.

**Why the toy gets stuck at about 1.7 Mbps.** When the delay rule fires on every round trip, each RTT the window gains +1 packet and is then cut to 85%. These balance when w = 0.85 × (w + 1), so w = 0.85 / 0.15 ≈ 5.7 packets, whatever the link speed. That predicts 5.7 × 1400 bytes per 35.5 ms RTT ≈ 1.8 Mbps, and we measured 1.70 Mbps (a window of about 5.4 packets). In the plot, the delay-signal window stays flat at about 5–6 packets while AIMD only keeps growing and halving. This also explains why the result gets worse on a faster link: we first ran E7 at 10 Mbps (data in `data/e7/bw10/`), where the toy got 1.89 Mbps, almost the same amount, but that was 20% of the link instead of 4%. The toy's window does not grow with the link, so CUBIC takes everything else.

**Connection to the lecture.** This is the known weakness of host-centric, delay-based congestion avoidance (TCP Vegas): it treats rising delay as an early warning and backs off before any loss, which keeps queues short when everyone does it, but next to a loss-based sender like CUBIC, which only backs off after a loss, the polite sender loses. We saw the same pattern in E6: when one flow obeys a signal that the other ignores (CUBIC backs off on random loss, BBR does not), the flow that ignores it takes the bandwidth.

**Limitations.** Our toy does not resend lost packets, so it measures congestion control only, not a full transport. Its throughput is UDP payload (1400 bytes per packet) while CUBIC's is TCP payload (1448 bytes per packet); after headers that is about 97% vs 96% of each packet on the wire, a difference of about 1.5%, too small to change the result. The toy-alone results come from a single 30 s run each, so they have no error bars; they are a check, not a full experiment.
