# URL Health Monitor

Monitor a list of URLs from your terminal. Checks status codes and latency on a schedule, logs results to CSV.

## Setup

```bash
pip install -r requirements.txt
```

## Usage

```bash
# Monitor with default 30-second interval
python main.py urls.txt

# Monitor with custom interval (60 seconds)
python main.py urls.txt 60
```

Edit `urls.txt` to add your URLs (one per line, `#` for comments).

Press `Ctrl+C` to stop. Results are saved to `health_log.csv`.

## urls.txt format

```
# My sites
https://mysite.com
https://api.mysite.com/health

# Third-party dependencies
https://api.stripe.com
```
