import json
import os
import re
import numpy as np
import matplotlib.pyplot as plt

DATA_DIR = "data\\e5" #windows
LOSS_RATES = ["0.01", "0.1", "0.5", "1", "2"] #match filename l<loss>
ALGOS = ["reno", "cubic", "bbr"]
TRIALS = [1, 2, 3, 4, 5]

CAPACITY_MBPS = 50.0 #link capacity C
MSS_BYTES = 1448
SKIP_SECONDS = 5.0 #skip slow start intervals starting before 5s

def parse_iperf_throughput(json_path):
    with open(json_path, "r") as f:
        text = f.read().strip()
    
    decoder = json.JSONDecoder()
    idx = 0
    objs = []
    while idx < len(text):
        obj, end = decoder.raw_decode(text, idx)
        objs.append(obj)
        idx = end
        while idx < len(text) and text[idx].isspace():
            idx += 1

    if len(objs) > 1:
        print(f"Note: {os.path.basename(json_path)} has {len(objs)} runs; using the last one.")

    data = objs[-1]
    bps_values = [
        interval["sum"]["bits_per_second"]
        for interval in data.get("intervals", [])
        if interval["sum"]["start"] >= SKIP_SECONDS
    ]
    return np.mean(bps_values) / 1e6 #bps to mbps

def parse_ss_avg_rtt_sec(ss_path):
    rtts_ms = []
    with open(ss_path, "r") as f:
        content = f.read()

    blocks = re.split(r"(?m)^\d+\.\d+\s*$", content) #split file by timestamp lines

    for block in blocks:
        if "rtt:" not in block:
            continue

        sockets = [] #find each socket's bytes_acked and rtt
        #each socket's stats appear on indented lines following header
        for line in block.splitlines():
            rtt_match = re.search(r"rtt:([\d.]+)/", line)
            acked_match = re.search(r"bytes_acked:(\d+)", line)
            if rtt_match:
                rtt_val = float(rtt_match.group(1))
                acked_val = int(acked_match.group(1)) if acked_match else 0
                sockets.append((acked_val, rtt_val))

        if sockets:
            #pick data socket(largest bytes_acked)
            _, data_rtt = max(sockets, key=lambda x: x[0])
            rtts_ms.append(data_rtt)

    return (np.mean(rtts_ms) / 1000.0) if rtts_ms else None #convert ms to s

def main():
    p_values = [float(l) / 100.0 for l in LOSS_RATES]
    results = {algo: {"mean": [], "std": []} for algo in ALGOS}
    mathis_preds = []

    for loss_str, p in zip(LOSS_RATES, p_values):
        reno_rtts = []

        for algo in ALGOS:
            trial_throughputs = []
            for t in TRIALS:
                base = f"e5_l{loss_str}_{algo}_t{t}"
                json_path = os.path.join(DATA_DIR, f"{base}.json")
                ss_path = os.path.join(DATA_DIR, f"{base}_ss.txt")

                if not os.path.exists(json_path):
                    print(f"Warning: Missing {json_path}")
                    continue

                trial_throughputs.append(parse_iperf_throughput(json_path))

                #collect Reno RTTs for Mathis model pred
                if algo == "reno" and os.path.exists(ss_path):
                    rtt_s = parse_ss_avg_rtt_sec(ss_path)
                    if rtt_s is not None:
                        reno_rtts.append(rtt_s)

            results[algo]["mean"].append(np.mean(trial_throughputs))
            results[algo]["std"].append(np.std(trial_throughputs, ddof=1))

        #Mathis model: x = (MSS/RTT) * sqrt(3/2p) capped at C
        avg_rtt_s = np.mean(reno_rtts)
        mathis_mbps = ((MSS_BYTES * 8) / avg_rtt_s) * np.sqrt(3.0 / (2.0 * p)) / 1e6
        mathis_preds.append(min(mathis_mbps, CAPACITY_MBPS))

    #plotting
    plt.figure(figsize=(8,5))

    styles = {
        "reno": {"color": "#1f77b4", "marker": "o", "label": "Reno"},
        "cubic": {"color": "#ff7f0e", "marker": "s", "label": "CUBIC"},
        "bbr": {"color": "#2ca02c", "marker": "^", "label": "BBR"},
    }

    for algo in ALGOS:
        plt.errorbar(
            p_values,
            results[algo]["mean"],
            yerr=results[algo]["std"],
            fmt=f"--{styles[algo]['marker']}",
            color=styles[algo]["color"],
            capsize=4,
            linewidth=1.8,
            label=styles[algo]["label"],
        )

    #overlay mathis curve
    plt.plot(
        p_values,
        mathis_preds,
        linestyle="--",
        color="black",
        linewidth=1.8,
        label="Mathis Model (capped at 50 Mbps)",
    )

    plt.xscale("log")
    plt.yscale("log")
    plt.xlabel("Packet Loss Probability (p)", fontsize=11)
    plt.ylabel("Steady-State Throughput (Mbps)", fontsize=11)
    plt.title("E5: Throughput vs. Random Packet Loss (Log-Log)", fontsize=13)
    plt.grid(True, which="both", linestyle=":", alpha=0.6)
    plt.legend()
    plt.tight_layout()

    plt.savefig("e5_loss_vs_throughput.png", dpi=300)
    print("Saved plot to e5_loss_vs_throughput.png")
    plt.show()

if __name__ == "__main__":
    main()
