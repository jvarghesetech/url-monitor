import sys
import time
import csv
import signal
from datetime import datetime
from pathlib import Path

try:
    import requests
    from rich.console import Console
    from rich.table import Table
    from rich.live import Live
    from rich import box
except ImportError:
    print("Run: pip install rich requests")
    sys.exit(1)

console = Console()
LOG_FILE = Path("health_log.csv")
running = True


def signal_handler(sig, frame):
    global running
    running = False


signal.signal(signal.SIGINT, signal_handler)


def load_urls(filepath):
    path = Path(filepath)
    if not path.exists():
        console.print(f"[red]File not found: {filepath}[/red]")
        sys.exit(1)
    urls = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                urls.append(line)
    return urls


def check_url(url, timeout=10):
    try:
        start = time.time()
        r = requests.get(url, timeout=timeout, allow_redirects=True)
        elapsed = (time.time() - start) * 1000
        return r.status_code, round(elapsed, 1), None
    except requests.ConnectionError:
        return None, None, "Connection refused"
    except requests.Timeout:
        return None, None, "Timeout"
    except Exception as e:
        return None, None, str(e)[:40]


def log_result(url, status, ms, error):
    fieldnames = ["timestamp", "url", "status", "ms", "error"]
    exists = LOG_FILE.exists()
    with open(LOG_FILE, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow({
            "timestamp": datetime.now().isoformat(),
            "url": url,
            "status": status or "",
            "ms": ms or "",
            "error": error or "",
        })


def status_color(status, error):
    if error:
        return "red"
    if status and 200 <= status < 300:
        return "green"
    if status and 300 <= status < 400:
        return "yellow"
    return "red"


def build_table(results, interval):
    table = Table(
        title=f"URL Health Monitor — every {interval}s — Ctrl+C to stop",
        box=box.ROUNDED,
        header_style="bold cyan",
    )
    table.add_column("URL", width=40)
    table.add_column("Status", justify="center", width=8)
    table.add_column("Latency", justify="right", width=10)
    table.add_column("Last Check", width=10)
    table.add_column("Result", width=20)

    for url, (status, ms, error, ts) in results.items():
        color = status_color(status, error)
        table.add_row(
            url,
            f"[{color}]{status or '—'}[/{color}]",
            f"{ms}ms" if ms else "—",
            ts or "—",
            f"[red]{error}[/red]" if error else "[green]OK[/green]",
        )
    return table


def monitor(urls, interval=30):
    results = {url: (None, None, None, None) for url in urls}
    console.print(f"[cyan]Monitoring {len(urls)} URL(s). Logging to {LOG_FILE}[/cyan]\n")

    with Live(build_table(results, interval), refresh_per_second=2, console=console) as live:
        while running:
            for url in urls:
                if not running:
                    break
                status, ms, error = check_url(url)
                ts = datetime.now().strftime("%H:%M:%S")
                results[url] = (status, ms, error, ts)
                log_result(url, status, ms, error)
                live.update(build_table(results, interval))

            for _ in range(interval):
                if not running:
                    break
                time.sleep(1)

    console.print(f"\n[yellow]Monitor stopped. Log saved to[/yellow] {LOG_FILE}")


def main():
    args = sys.argv[1:]
    if not args:
        console.print("Usage: urlmon <urls.txt> [interval_seconds]")
        console.print("\nurls.txt format: one URL per line, lines starting with # are ignored")
        sys.exit(1)

    urls = load_urls(args[0])
    interval = int(args[1]) if len(args) > 1 else 30

    if not urls:
        console.print("[red]No URLs found in file.[/red]")
        sys.exit(1)

    monitor(urls, interval)


if __name__ == "__main__":
    main()
