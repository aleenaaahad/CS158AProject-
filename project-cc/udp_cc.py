"""E7: our own congestion control over UDP (toy version)

UDP has no congestion control, so this program adds its own:
    - AIMD: grow by 1 packet per round trip, cut in half when a packet is lost.
    - Delay signal (optional): if round trips get slower, the queue is filling, so slow down a little BEFORE any packet is lost (like TCP Vegas)

The receiver sends back an ACK for every packet and saves the throughput in the same JSON format as iperf3, so parse.py can read it.
Lost packets are not resent: we only test congestion control, not reliability.
"""

import argparse
import json
import select
import socket
import struct
import time


PKT_SIZE = 1400               # Bytes per packet
HEADER = struct.Struct('!Id') # Each packet starts with: seq number, send time
INTERVAL = 0.5                # Measure throughput every 0.5 s (like iperf3 -i 0.5)
DUP_THRESH = 3                # Packet is lost if 3 newer packets were ACKed
DELAY_TARGET = 0.005          # Delay signal: allow 5 ms of extra waiting
DELAY_BACKOFF = 0.85          # Delay signal: shrink cwnd ro 85%
MIN_CWND = 2                  # Never go below 2 packets

# ------- receiver --------
def receive(port, out, max_time, idle):
    """ACK every packet, and save how fast data arrived (JON, like iperf3)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) # UDP Socket
    sock.bind(('0.0.0.0', port))
    sock.settimeout(0.2)
    start = last = None
    counts = {}   # Bytes received

    t_open = time.time()
    while time.time() - t_open < max_time:
        try:
            data, addr = sock.recvfrom(2048)
        except socket.timeout:
            if last is not None and time.time() - last > idle:
                break
            continue
        now = time.time()
        if start is None:
            start = now
        last = now
        sock.sendto(data[:HEADER.size], addr)  # ACK = send the header back
        k = int((now - start) / INTERVAL)
        counts[k] = counts.get(k, 0) + len(data)

    # Turn the byte counts into iperf3 style intervals (bits per second)
    n = max(counts) + 1 if counts else 0
    intervals = [{'sum': {'start': k * INTERVAL,
                          'bits_per_second': counts.get(k, 0) * 8 / INTERVAL}}
                 for k in range(n)]
    with open(out, 'w') as f:
        json.dump({'intervals': intervals, 'end': {'sum_sent': {'retransmits': 0}}}, f)



# ---------- sender ----------

class Sender:
    """Keeps track of our window and decides when to speed up or slow down."""

    def __init__(self, delay_signal):
        self.delay_signal = delay_signal   # are we using the delay rule too?
        self.cwnd = float(MIN_CWND)        # start with a small window
        self.ssthresh = float('inf')       # grow fast until the first loss
        self.srtt = None                   # average round trip time
        self.min_rtt = float('inf')        # fastest round trip we've seen
        self.last_cut = 0.0                # last time we slowed down
        self.inflight = {}                 # packets sent but not ACKed yet
        self.highest_acked = -1
        self.losses = 0

    def can_cut(self, now):
        """Only slow down once per round trip, like TCP does."""
        return self.srtt is not None and now - self.last_cut > self.srtt

    def on_ack(self, seq, sent_at, now):
        """An ACK came back: check how long it took, then speed up or slow down."""
        if seq not in self.inflight:
            return                         # we already gave up on this one
        del self.inflight[seq]
        rtt = now - sent_at
        self.min_rtt = min(self.min_rtt, rtt)
        self.srtt = rtt if self.srtt is None else 0.875 * self.srtt + 0.125 * rtt
        self.highest_acked = max(self.highest_acked, seq)

        # Delay rule: the trip got 5 ms slower than our best, so the queue
        # is filling up. Slow down a bit before anything gets lost.
        if self.delay_signal and rtt - self.min_rtt > DELAY_TARGET and self.can_cut(now):
            self.cwnd = max(MIN_CWND, self.cwnd * DELAY_BACKOFF)
            self.ssthresh = self.cwnd
            self.last_cut = now
            return

        # Speed up: fast at the start, then +1 packet per round trip
        if self.cwnd < self.ssthresh:
            self.cwnd += 1
        else:
            self.cwnd += 1 / self.cwnd

    def detect_losses(self, now):
        """A packet is lost if 3 newer ones got ACKed, or it took way too long."""
        timeout = max(0.2, 4 * self.srtt) if self.srtt else 1.0
        lost = [s for s, t in self.inflight.items()
                if s < self.highest_acked - DUP_THRESH or now - t > timeout]
        for s in lost:
            del self.inflight[s]
        if lost:
            self.losses += len(lost)
            if self.can_cut(now):          # lost something, so cut the window in half
                self.cwnd = max(MIN_CWND, self.cwnd / 2)
                self.ssthresh = self.cwnd
                self.last_cut = now


def send(dst, port, duration, delay_signal, log):
    """Keep sending, read the ACKs, and write down what happens."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)
    s = Sender(delay_signal)
    padding = b'x' * (PKT_SIZE - HEADER.size)
    seq = 0
    start = time.time()
    next_log = start
    with open(log, 'w') as f:
        f.write('t,cwnd,srtt_ms,min_rtt_ms,inflight,losses\n')
        while (now := time.time()) - start < duration:
            # 1. Send more if our window has room
            while len(s.inflight) < int(s.cwnd):
                try:
                    sock.sendto(HEADER.pack(seq, now) + padding, (dst, port))
                except BlockingIOError:
                    break
                s.inflight[seq] = now
                seq += 1
            # 2. Read the ACKs that came back
            if select.select([sock], [], [], 0.001)[0]:
                while True:
                    try:
                        data = sock.recv(64)
                    except BlockingIOError:
                        break
                    ack_seq, sent_at = HEADER.unpack(data[:HEADER.size])
                    s.on_ack(ack_seq, sent_at, time.time())
            # 3. Check if anything got lost
            s.detect_losses(time.time())
            # 4. Write down the window and RTT every 50 ms
            if now >= next_log:
                srtt = s.srtt * 1000 if s.srtt else 0
                min_rtt = s.min_rtt * 1000 if s.srtt else 0
                f.write(f'{now - start:.3f},{s.cwnd:.2f},{srtt:.2f},{min_rtt:.2f},'
                        f'{len(s.inflight)},{s.losses}\n')
                next_log += 0.05


def main():
    """Read the command line and run either the receiver or the sender."""
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='mode', required=True)
    r = sub.add_parser('recv')
    r.add_argument('--port', type=int, default=6000)
    r.add_argument('--out', required=True, help='where to save the throughput (JSON)')
    r.add_argument('--max-time', type=float, default=90)
    r.add_argument('--idle', type=float, default=3, help='stop after this many quiet seconds')
    s = sub.add_parser('send')
    s.add_argument('--dst', required=True)
    s.add_argument('--port', type=int, default=6000)
    s.add_argument('--time', type=float, default=60)
    s.add_argument('--delay-signal', action='store_true')
    s.add_argument('--log', required=True, help='where to save the window and RTT (CSV)')
    a = p.parse_args()
    if a.mode == 'recv':
        receive(a.port, a.out, a.max_time, a.idle)
    else:
        send(a.dst, a.port, a.time, a.delay_signal, a.log)


if __name__ == '__main__':
    main()
