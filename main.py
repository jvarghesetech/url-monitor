import sys
import time
import csv
import json
import signal
import smtplib
import statistics
from datetime import datetime
from pathlib import Path
from collections import defaultdict, deque
from email.mime.text import MIMEText

try:
    import requests
    from rich.console import Console
    from rich.table import Table
    from rich.live import Live
    from rich.panel import Panel
    from rich.layout import Layout
    from rich import box
except ImportError:
    print("Run: pip install rich requests")
    sys.exit(1)

console = Console()
LOG_FILE = Path("health_log.csv")
CONFIG_FILE = Path("monitor_config.json")

running = True
def signal_handler(sig, frame):
    global running
    running = False
signal.signal(signal.SIGINT, signal_handler)


# ── Config ────────────────────────────────────────────────────────────────────

def load_config():
    defaults = {
        "timeout": 10,
        "interval": 30,
        "alert_threshold": 3,
        "smtp_host": "",
        "smtp_port": 587,
        "smtp_user": "",
        "smtp_pass": "",
        "alert_email": "",
        "history_size": 20,
    }
    if not CONFIG_FILE.exists():
        return defaults
    with open(CONFIG_FILE) as f:
        return {**defaults, **json.load(f)}


# ── URL loading ───────────────────────────────────────────────────────────────

def load_urls(filepath):
    path = Path(filepath)
    if not path.exists():
        console.print(f"[red]File not found: {filepath}[/red]")
        sys.exit(1)
    urls = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            parts = line.split(None, 1)
            url = parts[0]
            label = parts[1] if len(parts) > 1 else url
            urls.append((url, label))
    return urls


# ── Checking ──────────────────────────────────────────────────────────────────

def check_url(url, timeout=10):
    try:
        start = time.time()
        r = requests.get(url, timeout=timeout, allow_redirects=True,
                         headers={"User-Agent": "urlmon/1.0"})
        elapsed = (time.time() - start) * 1000
        return r.status_code, round(elapsed, 1), None, len(r.content)
    except requests.ConnectionError:
        return None, None, "Connection refused", 0
    except requests.Timeout:
        return None, None, f"Timeout (>{timeout}s)", 0
    except Exception as e:
        return None, None, str(e)[:40], 0


# ── Logging ───────────────────────────────────────────────────────────────────

def log_result(url, label, status, ms, error, size):
    fieldnames = ["timestamp", "url", "label", "status", "ms", "size_bytes", "error"]
    exists = LOG_FILE.exists()
    with open(LOG_FILE, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow({
            "timestamp": datetime.now().isoformat(),
            "url": url, "label": label,
            "status": status or "",
            "ms": ms or "",
            "size_bytes": size or "",
            "error": error or "",
        })


# ── Alerts ────────────────────────────────────────────────────────────────────

def send_email_alert(url, error, cfg):
    if not cfg.get("smtp_host") or not cfg.get("alert_email"):
        return
    try:
        msg = MIMEText(f"URL DOWN: {url}\nError: {error}\nTime: {datetime.now()}")
        msg["Subject"] = f"[urlmon] DOWN: {url}"
        msg["From"] = cfg["smtp_user"]
        msg["To"] = cfg["alert_email"]
        with smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"]) as s:
            s.starttls()
            s.login(cfg["smtp_user"], cfg["smtp_pass"])
            s.send_message(msg)
        console.print(f"[yellow]Alert sent for {url}[/yellow]")
    except Exception as e:
        console.print(f"[red]Email alert failed: {e}[/red]")


# ── Display ───────────────────────────────────────────────────────────────────

def status_color(status, error):
    if error:
        return "red"
    if status and 200 <= status < 300:
        return "green"
    if status and 300 <= status < 400:
        return "yellow"
    return "red"


def latency_color(ms):
    if ms is None:
        return "dim"
    if ms < 300:
        return "green"
    if ms < 1000:
        return "yellow"
    return "red"


def sparkline(history):
    if not history:
        return "[dim]—[/dim]"
    bars = "▁▂▃▄▅▆▇█"
    valid = [h for h in history if h is not None]
    if not valid:
        return "[dim]—[/dim]"
    mn, mx = min(valid), max(valid)
    rng = mx - mn or 1
    line = ""
    for v in history[-10:]:
        if v is None:
            line += "[red]✗[/red]"
        else:
            idx = int((v - mn) / rng * (len(bars) - 1))
            color = latency_color(v)
            line += f"[{color}]{bars[idx]}[/{color}]"
    return line


def uptime_pct(history):
    if not history:
        return "—"
    up = sum(1 for s in history if s == "up")
    return f"{(up / len(history)) * 100:.1f}%"


def build_table(results, interval, cfg):
    table = Table(
        title=f"URL Health Monitor — refresh every {interval}s — Ctrl+C to stop",
        box=box.ROUNDED, header_style="bold cyan", expand=True,
    )
    table.add_column("Label", width=20)
    table.add_column("Status", justify="center", width=8)
    table.add_column("Latency", justify="right", width=10)
    table.add_column("Size", justify="right", width=9)
    table.add_column("Checks", justify="right", width=7)
    table.add_column("Uptime", justify="right", width=8)
    table.add_column("Avg ms", justify="right", width=8)
    table.add_column("Trend", width=12)
    table.add_column("Last Check", width=10)
    table.add_column("Result", width=20)

    for url, (label, status, ms, error, ts, history_ms, history_up, check_count, size) in results.items():
        color = status_color(status, error)
        lc = latency_color(ms)
        valid_ms = [h for h in history_ms if h is not None]
        avg_ms = f"{statistics.mean(valid_ms):.0f}ms" if valid_ms else "—"
        size_str = f"{size // 1024}KB" if size and size > 1024 else (f"{size}B" if size else "—")

        table.add_row(
            label,
            f"[{color}]{status or '—'}[/{color}]",
            f"[{lc}]{ms}ms[/{lc}]" if ms else "[dim]—[/dim]",
            size_str,
            str(check_count),
            uptime_pct(history_up),
            avg_ms,
            sparkline(history_ms),
            ts or "—",
            f"[red]{error}[/red]" if error else "[green]OK[/green]",
        )
    return table


def build_stats_panel(results):
    all_ms = []
    total_up = total_checks = 0
    for _, (label, status, ms, error, ts, history_ms, history_up, check_count, size) in results.items():
        valid = [h for h in history_ms if h is not None]
        all_ms.extend(valid)
        total_up += sum(1 for s in history_up if s == "up")
        total_checks += len(history_up)

    if not all_ms:
        return Panel("[dim]No data yet[/dim]", title="Stats")

    overall_uptime = f"{(total_up / total_checks * 100):.1f}%" if total_checks else "—"
    lines = [
        f"Overall uptime:  [green]{overall_uptime}[/green]",
        f"Avg latency:     [cyan]{statistics.mean(all_ms):.0f}ms[/cyan]",
        f"Min latency:     [green]{min(all_ms):.0f}ms[/green]",
        f"Max latency:     [red]{max(all_ms):.0f}ms[/red]",
        f"URLs monitored:  [bold]{len(results)}[/bold]",
    ]
    return Panel("   ".join(lines), title="[bold]Live Stats[/bold]", expand=True)


# ── Report ────────────────────────────────────────────────────────────────────

def show_report(log_file=None):
    path = Path(log_file or LOG_FILE)
    if not path.exists():
        console.print("[red]No log file found.[/red]")
        return
    rows = []
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        console.print("[yellow]Log is empty.[/yellow]")
        return

    by_url = defaultdict(list)
    for r in rows:
        by_url[r["url"]].append(r)

    table = Table(title=f"Report — {len(rows)} checks across {len(by_url)} URLs",
                  box=box.ROUNDED, header_style="bold magenta")
    table.add_column("URL", width=35)
    table.add_column("Checks", justify="right", width=8)
    table.add_column("Uptime", justify="right", width=8)
    table.add_column("Avg ms", justify="right", width=8)
    table.add_column("Min ms", justify="right", width=8)
    table.add_column("Max ms", justify="right", width=8)
    table.add_column("Errors", justify="right", width=8)

    for url, entries in by_url.items():
        ms_vals = [float(e["ms"]) for e in entries if e["ms"]]
        errors = sum(1 for e in entries if e["error"])
        up = sum(1 for e in entries if e["status"] and 200 <= int(e["status"]) < 400)
        uptime = f"{(up / len(entries) * 100):.1f}%"
        table.add_row(
            url,
            str(len(entries)),
            uptime,
            f"{statistics.mean(ms_vals):.0f}" if ms_vals else "—",
            f"{min(ms_vals):.0f}" if ms_vals else "—",
            f"{max(ms_vals):.0f}" if ms_vals else "—",
            str(errors),
        )
    console.print(table)


# ── Monitor ───────────────────────────────────────────────────────────────────

def monitor(urls, interval=30, cfg=None):
    cfg = cfg or load_config()
    timeout = cfg.get("timeout", 10)
    alert_threshold = cfg.get("alert_threshold", 3)
    history_size = cfg.get("history_size", 20)

    results = {}
    fail_counts = defaultdict(int)

    for url, label in urls:
        results[url] = (label, None, None, None, None,
                        deque(maxlen=history_size), deque(maxlen=history_size), 0, 0)

    console.print(f"[cyan]Monitoring {len(urls)} URL(s). Logging to {LOG_FILE}[/cyan]\n")

    with Live(build_table(results, interval, cfg), refresh_per_second=2, console=console) as live:
        while running:
            for url, label in urls:
                if not running:
                    break
                status, ms, error, size = check_url(url, timeout)
                ts = datetime.now().strftime("%H:%M:%S")

                label, _, _, _, _, hist_ms, hist_up, check_count, _ = results[url]
                hist_ms.append(ms)
                hist_up.append("up" if not error and status and status < 400 else "down")
                results[url] = (label, status, ms, error, ts, hist_ms, hist_up, check_count + 1, size)

                log_result(url, label, status, ms, error, size)

                if error:
                    fail_counts[url] += 1
                    if fail_counts[url] == alert_threshold:
                        console.print(f"[bold red]ALERT: {url} has been down {alert_threshold} times[/bold red]")
                        send_email_alert(url, error, cfg)
                else:
                    if fail_counts[url] >= alert_threshold:
                        console.print(f"[bold green]RECOVERY: {url} is back up[/bold green]")
                    fail_counts[url] = 0

                live.update(build_table(results, interval, cfg))

            for _ in range(interval):
                if not running:
                    break
                time.sleep(1)

    console.print(f"\n[yellow]Monitor stopped.[/yellow] Log saved to {LOG_FILE}")
    console.print("\n")
    build_stats_panel(results)


# ── Usage ─────────────────────────────────────────────────────────────────────

def usage():
    console.print("""
[bold cyan]URL Health Monitor[/bold cyan]

  [yellow]urlmon[/yellow] <urls.txt>                    Monitor with default interval
  [yellow]urlmon[/yellow] <urls.txt> 60                 Custom interval (seconds)
  [yellow]urlmon[/yellow] <urls.txt> --timeout 5        Set request timeout
  [yellow]urlmon[/yellow] <urls.txt> --alert 5          Alert after N consecutive failures
  [yellow]urlmon[/yellow] <urls.txt> --log mylog.csv    Custom log file
  [yellow]urlmon[/yellow] report                        Show report from log
  [yellow]urlmon[/yellow] report mylog.csv              Report from specific log
  [yellow]urlmon[/yellow] check <url>                   One-off check of a single URL

urls.txt format:
  https://example.com           My Site
  https://api.example.com       API
  # lines starting with # are ignored
""")


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("--help", "-h", "help"):
        usage()
        return

    if args[0] == "report":
        log = args[1] if len(args) > 1 else None
        show_report(log)
        return

    if args[0] == "check":
        if len(args) < 2:
            console.print("[red]Usage: urlmon check <url>[/red]")
            return
        url = args[1]
        console.print(f"[cyan]Checking[/cyan] {url}...")
        status, ms, error, size = check_url(url)
        color = status_color(status, error)
        if error:
            console.print(Panel(f"[red]{error}[/red]", title="DOWN", expand=False))
        else:
            console.print(Panel(
                f"Status:  [{color}]{status}[/{color}]\n"
                f"Latency: [cyan]{ms}ms[/cyan]\n"
                f"Size:    {size // 1024 if size > 1024 else size}{'KB' if size > 1024 else 'B'}",
                title="[green]UP[/green]", expand=False,
            ))
        return

    urls_file = args[0]
    cfg = load_config()
    interval = cfg.get("interval", 30)
    log_override = None

    i = 1
    while i < len(args):
        a = args[i]
        if a == "--timeout" and i + 1 < len(args):
            cfg["timeout"] = int(args[i + 1]); i += 2
        elif a == "--alert" and i + 1 < len(args):
            cfg["alert_threshold"] = int(args[i + 1]); i += 2
        elif a == "--log" and i + 1 < len(args):
            log_override = args[i + 1]; i += 2
        elif a.isdigit():
            interval = int(a); i += 1
        else:
            i += 1

    if log_override:
        global LOG_FILE
        LOG_FILE = Path(log_override)

    urls = load_urls(urls_file)
    if not urls:
        console.print("[red]No URLs found.[/red]")
        return

    monitor(urls, interval, cfg)


if __name__ == "__main__":
    main()
