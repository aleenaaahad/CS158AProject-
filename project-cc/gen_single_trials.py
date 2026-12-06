"""Write Mininet commands for a batch of single-flow trials.

Usage:
    python3 gen_single_trials.py <prefix> <algo> <first> <last> > batch.txt
Then, at the mininet> prompt:
    source batch.txt

The output naming convention is the one consumed by analyze_e2.py:
    data/e2/<prefix>_tN.json
    data/e2/<prefix>_tN_ss.txt
"""

import sys


RECORDER = ("snd0 timeout 65 sh -c 'while :; do date +%s.%N; "
            "ss -tin dst 10.0.0.101:5201; sleep 0.01; done' "
            "> {name}_ss.txt &")
FLOW = ("snd0 iperf3 -c 10.0.0.101 -C {algo} -t 60 -i 0.5 -J "
        "--logfile {name}.json")


def trial_commands(prefix, algo, trial):
    name = f"{prefix}_t{trial}"
    return [
        RECORDER.format(name=name),
        FLOW.format(algo=algo, name=name),
        "sh sleep 10",
    ]


def main():
    if len(sys.argv) != 5:
        raise SystemExit(
            "usage: gen_single_trials.py <prefix> <algo> <first> <last>")
    prefix, algo, first, last = sys.argv[1:]
    for trial in range(int(first), int(last) + 1):
        for line in trial_commands(prefix, algo, trial):
            print(line)


if __name__ == '__main__':
    main()
