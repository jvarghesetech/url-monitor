# URL Health Monitor

Monitor any list of URLs from your terminal. Live dashboard with uptime, latency trends, alerts, and historical reports.

## Setup

```bash
pip install -r requirements.txt
pip install .   # global command
```

## Usage

### Monitor URLs
```bash
urlmon urls.txt           # default 30s interval
urlmon urls.txt 60        # custom interval in seconds
urlmon urls.txt --timeout 5       # 5s request timeout
urlmon urls.txt --alert 3         # alert after 3 consecutive failures
urlmon urls.txt --log mylog.csv   # custom log file
```

### One-off check
```bash
urlmon check https://google.com
```

### Historical report
```bash
urlmon report               # report from health_log.csv
urlmon report mylog.csv     # from a specific log
```

## urls.txt format

```
# Lines starting with # are ignored
https://mysite.com            My Site
https://api.mysite.com        API Server
https://github.com            GitHub
```
The second column is an optional friendly label shown in the dashboard.

## Dashboard columns

| Column | Description |
|--------|-------------|
| Label | Friendly name from urls.txt |
| Status | HTTP status code |
| Latency | Response time in ms (green < 300ms, yellow < 1s, red > 1s) |
| Size | Response body size |
| Checks | Total number of checks performed |
| Uptime | % of checks that returned a successful status |
| Avg ms | Average latency across all checks |
| Trend | Sparkline of last 10 latency readings |
| Last Check | Time of most recent check |
| Result | OK or error message |

## Alerts

- **Console alert** — printed when a URL fails `--alert` times in a row (default: 3)
- **Recovery alert** — printed when a previously down URL comes back up
- **Email alert** — configure SMTP in `monitor_config.json` for email notifications

### monitor_config.json
```json
{
  "timeout": 10,
  "interval": 30,
  "alert_threshold": 3,
  "history_size": 20,
  "smtp_host": "smtp.gmail.com",
  "smtp_port": 587,
  "smtp_user": "you@gmail.com",
  "smtp_pass": "your_app_password",
  "alert_email": "alerts@yoursite.com"
}
```
