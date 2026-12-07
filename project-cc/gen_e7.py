"""E7 trials: our toy UDP flow vs CUBIC.

Usage:
    python3 gen_e7.py <prefix> <first> <last> [--delay-signal] > batch.txt
Then at the mininet> prompt:
    source batch.txt

Each trial:
  1. start our receiver on rcv0
  2. start an ss recorder for the CUBIC flow (to see its RTT)
  3. start CUBIC from snd1 to rcv1 (in the background)
  4. start our toy sender from snd0 to rcv0 (runs 60 s)
  5. wait 10 s so everything finishes
"""

import sys

from gen_trials import RECORDER, FLOW   # reuse the commands we already have

RECV = 'rcv0 python3 udp_cc.py recv --port 6000 --out {name}.json &'
SEND = 'snd0 python3 udp_cc.py send --dst 10.0.0.101 --port 6000 --time 60{flag} --log {name}.csv'


def trial_commands(prefix, trial, delay_signal):
    """The commands for one trial."""
    toy = f'{prefix}_t{trial}_snd0'
    cubic = f'{prefix}_t{trial}_snd1'
    flag = ' --delay-signal' if delay_signal else ''
    return [
        RECV.format(name=toy),
        'sh sleep 1',                     # give the receiver a second to start
        RECORDER.format(host='snd1', ip='10.0.0.102', name=cubic),
        FLOW.format(host='snd1', ip='10.0.0.102', algo='cubic', name=cubic) + ' &',
        SEND.format(name=toy, flag=flag),
        'sh sleep 10',                    # let the receiver and recorder finish
    ]


def main():
    prefix, first, last = sys.argv[1:4]
    delay_signal = '--delay-signal' in sys.argv[4:]
    for trial in range(int(first), int(last) + 1):
        for line in trial_commands(prefix, trial, delay_signal):
            print(line)


if __name__ == '__main__':
    main()
