"""
Traffic-surge simulator for the Auto Scaling demo.

Sends many requests at once to your load balancer, like thousands of people
opening the site during a disaster, and shows which EC2 instances answered.
Run it from your laptop (needs only Python, no extra packages):

    python scripts/load_test.py http://YOUR-LOAD-BALANCER-DNS  --minutes 10 --threads 40

While it runs, watch EC2 -> Auto Scaling Groups -> Activity, and the CPU graph
in CloudWatch. When average CPU stays above the target, a new instance starts.
For a faster, guaranteed CPU spike see "Option B" in AWS_SETUP_GUIDE.md.
"""
import argparse
import re
import threading
import time
import urllib.request
from collections import Counter

PAGES = ["/", "/shelters", "/report", "/help"]


def worker(base, stop_at, stats, lock):
    i = 0
    while time.time() < stop_at:
        url = base + PAGES[i % len(PAGES)]
        i += 1
        try:
            body = urllib.request.urlopen(url, timeout=15).read().decode("utf-8", "ignore")
            match = re.search(r"Served by ([^<]+)<", body)
            server = match.group(1).strip() if match else "unknown"
            with lock:
                stats["ok"] += 1
                stats["servers"][server] += 1
        except Exception:  # noqa: BLE001
            with lock:
                stats["errors"] += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url", help="e.g. http://disaster-alb-123.ap-southeast-2.elb.amazonaws.com")
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--threads", type=int, default=40)
    args = parser.parse_args()

    base = args.url.rstrip("/")
    stop_at = time.time() + args.minutes * 60
    stats = {"ok": 0, "errors": 0, "servers": Counter()}
    lock = threading.Lock()
    threads = [threading.Thread(target=worker, args=(base, stop_at, stats, lock), daemon=True)
               for _ in range(args.threads)]
    for t in threads:
        t.start()

    print(f"Sending traffic to {base} for {args.minutes} min with {args.threads} threads. Ctrl+C to stop.\n")
    last = 0
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(10)
            with lock:
                done, errors, servers = stats["ok"], stats["errors"], dict(stats["servers"])
            rate = (done - last) / 10
            last = done
            print(f"{time.strftime('%H:%M:%S')}  {rate:6.1f} req/s  ok={done}  errors={errors}")
            for name, count in sorted(servers.items()):
                print(f"           {name}: {count} responses")
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
