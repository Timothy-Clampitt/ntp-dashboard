# TECHNICAL.md — NTP Device Dashboard

## Table of Contents
1. [Project Overview](#1-project-overview)
2. [Architecture Overview](#2-architecture-overview)
3. [File Structure](#3-file-structure)
4. [How poll.py Works](#4-how-pollpy-works)
5. [How app.py Works](#5-how-apppy-works)
6. [How index.html Works](#6-how-indexhtml-works)
7. [Docker Architecture](#7-docker-architecture)
8. [Key Technical Challenges Solved](#8-key-technical-challenges-solved)
9. [API Endpoints Used](#9-api-endpoints-used)
10. [Data Flow](#10-data-flow)
11. [Security Considerations](#11-security-considerations)

---

## 1. Project Overview

This project is a network monitoring dashboard built to poll Microchip NTP
(Network Time Protocol) synchronization servers on an enterprise network.
It was built to solve a real operational problem — there was no central tool
to view the health, peering relationships, and software versions of all NTP
devices across the network simultaneously.

The dashboard:
- Discovers which devices are online using TCP port checks
- Queries each device's REST API for status information
- Displays results in a web browser with color coded status indicators
- Caches results for fast page loads
- Exports data to CSV for reporting
- Runs in a Docker container for portability

---

## 2. Architecture Overview

```
devices.txt (master IP list)
      |
      v
poll.py: run_ping_check()
      |
      | TCP port 443 check on each IP
      |
      v
online_devices.txt        offline_devices.txt
      |
      v
poll.py: poll_all_devices()
      |
      | REST API calls to each device
      | /api/v1/system/inventory
      | /api/v1/ntp/assoc
      | /api/v1/ntp/sysinfo
      |
      v
app.py: cache{}
      |
      v
Flask web server (port 5000)
      |
      v
index.html (Jinja2 template)
      |
      v
Browser dashboard
```

The application has three main layers:

| Layer | File | Responsibility |
|---|---|---|
| Data collection | `poll.py` | Queries devices via REST API |
| Web server | `app.py` | Serves dashboard and handles requests |
| Presentation | `index.html` | Displays data in browser |

---

## 3. File Structure

```
network-dashboard/
├── app.py                  # Flask web application and caching
├── poll.py                 # Device polling and data collection
├── devices.txt             # Master list of all NTP device IPs
├── online_devices.txt      # Auto-generated list of reachable devices
├── offline_devices.txt     # Auto-generated list of unreachable devices
├── ntp_peers.json          # IPv4/IPv6 to hostname mapping for NTP peers
├── Dockerfile              # Container build instructions
├── start.sh                # Launch script with credential prompts
├── requirements.txt        # Python package dependencies
└── templates/
    └── index.html          # Dashboard web page template
```

---

## 4. How poll.py Works

`poll.py` is the engine of the application. It handles all communication
with the NTP devices and returns structured data to `app.py`.

### Imports

```python
import requests    # Makes HTTP calls to device REST APIs
import urllib3     # Suppresses SSL certificate warnings
import socket      # Checks if devices are reachable on port 443
import json        # Reads the ntp_peers.json mapping file
```

### Global Variables

```python
GNSS_SERVERS = ["x.x.x.x", ...]
```
A hardcoded list of IP addresses for GNSS reference servers. These devices
always display stratum 0, Clock Source GNSS, and N/A for NTP Peer —
regardless of what the API returns — because they are primary time references,
not NTP clients.

```python
session_cache = {}
```
An in-memory dictionary that remembers every device seen online during the
current session. If a device goes offline after being seen online, it continues
to appear in the dashboard with an "offline" status rather than disappearing
entirely.

---

### Function: check_online(ip)

**What it does:** Tests if a device is reachable on TCP port 443 (HTTPS).

**Why we use it:** A TCP port check is more reliable than ICMP ping in
enterprise environments where ping is often blocked by firewalls. Since we
communicate with devices over HTTPS, if port 443 is open we know we can
reach the device's API.

**How it works:**
```python
def check_online(ip):
    try:
        sock = socket.create_connection((ip, 443), timeout=2)
        sock.close()
        return True
    except:
        return False
```
It attempts to open a TCP connection to port 443 with a 2 second timeout.
If it succeeds the device is online. If it fails the device is offline.

---

### Function: run_ping_check()

**What it does:** Reads all IPs from `devices.txt`, checks each one, and
writes results to `online_devices.txt` and `offline_devices.txt`.

**Why we use it:** We separate the port check from the API polling so we
don't waste time making API calls to devices that are unreachable. This runs
once at startup and then every 30 minutes in the background.

**How it works:**
1. Opens `devices.txt` and reads each IP line by line
2. Skips blank lines and lines starting with `#` (comments)
3. Calls `check_online()` for each IP
4. Writes online IPs to `online_devices.txt`
5. Writes offline IPs to `offline_devices.txt`

---

### Function: load_peers()

**What it does:** Reads `ntp_peers.json` and returns it as a Python list.

**Why we use it:** The NTP association API returns IP addresses for peers,
but we want to display hostnames. The JSON file acts as a static DNS —
a lookup table mapping IPv4 and IPv6 addresses to human readable hostnames.

---

### Function: lookup_peer(ip, peer_list)

**What it does:** Takes a raw IP address from the NTP association data and
returns the corresponding hostname from `ntp_peers.json`.

**Why we use it:** NTP devices report their peers by IP address. This function
converts those IPs to readable hostnames for display in the dashboard.

**How it works:**
1. Returns N/A immediately if ip is empty or already N/A
2. Strips NTP tally code prefixes (`*`, `+`, `x`, `-`, `#`, space)
3. Returns N/A if the cleaned IP starts with 127. (local clock)
4. Searches the peer list for matching IPv4 or IPv6
5. Returns the hostname if found, or the cleaned IP if not found

**NTP Tally Codes stripped:**

| Code | Meaning |
|---|---|
| `*` | Currently synced (sys.peer) |
| `+` | Valid candidate |
| `x` | False ticker |
| `-` | Outlier |
| `#` | Too far away |
| ` ` | Not considered |

---

### Function: get_ntp_assoc(ip, username, password)

**What it does:** Queries `/api/v1/ntp/assoc` and returns the active peer's
IP, stratum and time reference.

**Why we use it:** The NTP association endpoint shows all configured peers
and their status. We use it to populate the NTP Peer and Peer Source columns.

**How it works:**
The function uses a two-pass approach:

**Pass 1 — Look for sys.peer:**
Iterates through all association entries looking for one where `tallyMode`
contains `sys.peer`. This is the device's currently active sync source.

**Pass 2 — Fallback to any valid entry:**
If no sys.peer is found looks for any entry that:
- Doesn't start with 127. (not a local clock)
- Doesn't contain "reject" in tallyMode
- Doesn't have stratum 16 (unsynchronized)

**RefID cleanup:**
If the refID looks like an IP address (starts with a digit) it's replaced
with "NTP" because stratum 2+ devices report their upstream peer's IP as
their refID rather than a source type like IRIG or GNSS.

---

### Function: get_local_sysinfo(ip, username, password)

**What it does:** Queries `/api/v1/ntp/sysinfo` and returns the device's
local stratum and clock source.

**RefID interpretation:**

| RefID format | Meaning | Display |
|---|---|---|
| Starts with `.` e.g. `.IRIG.` | Source type | Strip dots → `IRIG` |
| Known name e.g. `IRIG`, `GNSS` | Source type | Display as-is |
| Starts with digit e.g. `99.x.x.x` | IP of upstream peer | Display as `NTP` |
| Empty or unknown | No source | Display as `N/A` |

---

### Function: build_client_map(all_ips, username, password)

**What it does:** Queries every online device's NTP associations and counts
how many devices are actively syncing to each server.

**Why we use it:** To populate the NTP Clients column.

**How it works:**
1. Builds an IP map from `ntp_peers.json` — both IPv4 and IPv6 map to IPv4
2. For each online device queries its NTP associations
3. Only counts entries where the raw remote starts with `*` (sys.peer)
4. Uses `already_counted` set to prevent double counting when a device has
   both IPv4 and IPv6 entries pointing to the same server
5. Resolves IPv6 peer addresses to IPv4 using the IP map before counting

**Why only `*` entries:**
NTP devices often have multiple peers configured for redundancy. Only the
`*` (sys.peer) entry represents the peer the device is actually getting
time from right now.

---

### Function: poll_device(ip, username, password, peer_list)

**What it does:** Makes all necessary API calls for one device and returns
a complete data dictionary.

**How it works:**
1. Calls `/api/v1/system/inventory` for hostname and software version
2. Calls `get_ntp_assoc()` for peer information
3. Calls `get_local_sysinfo()` for local stratum and clock source
4. Calls `lookup_peer()` to convert peer IP to hostname
5. Checks if IP is in `GNSS_SERVERS` and overrides values if so
6. Saves result to `session_cache` for offline tracking
7. If any call fails and device was previously seen, returns it as offline

---

### Function: poll_all_devices(username, password)

**What it does:** Orchestrates the polling of all online devices and returns
a complete list of results including offline devices.

**How it works:**
1. Reads all online IPs from `online_devices.txt`
2. Builds the client map
3. Polls each online device and adds client count to result
4. Reads `offline_devices.txt` and adds previously seen offline devices

---

## 5. How app.py Works

`app.py` is the Flask web server. It handles HTTP requests from browsers
and serves the dashboard.

### Imports

```python
from flask import Flask, render_template, Response, redirect
```
- `Flask` — creates the web application
- `render_template` — renders HTML templates with data
- `Response` — builds custom HTTP responses (used for CSV download)
- `redirect` — sends browser to a different URL

```python
import threading
import time
```
Used for background threads that refresh data automatically.

---

### Credential Handling

```python
USERNAME = os.getenv("NTP_USER") or input("Username: ")
PASSWORD = os.getenv("NTP_PASS") or getpass.getpass("Password: ")
```

Credentials are handled in two ways:
1. **Environment variables** — when running in Docker, credentials are passed
   via `--env-file` in `start.sh`
2. **Interactive prompt** — when running directly, the user types credentials

Credentials are never stored on disk or hardcoded in the script.

---

### Caching

```python
cache = {
    "results": [],
    "last_updated": "Never"
}
```

The cache stores the latest poll results in memory. Every page load reads
from the cache rather than making live API calls. This reduces page load
time from ~2 minutes (polling 29 devices) to ~0.02 seconds.

---

### Background Threads

**background_poller():**
Runs forever in a background thread. Sleeps 5 minutes then polls all devices
and updates the cache.

**background_ping_check():**
Runs every 30 minutes to update which devices are online or offline.

---

### Routes

**`/` — Main dashboard:**
Serves the dashboard instantly from cache.

**`/refresh` — Manual refresh:**
Triggered by the Refresh Device Status button. Runs a full port check
and poll immediately then redirects back to the dashboard.

**`/download` — CSV export:**
Generates a CSV file from the cached results and sends it to the browser
as a file download. Uses `io.StringIO()` to build the CSV in memory without
writing to disk.

---

## 6. How index.html Works

`index.html` is a Jinja2 template — an HTML file with special tags that
Flask fills in with real data before sending to the browser.

### Two Languages in One File

```html
<!-- Pure HTML — static structure -->
<table>
    <th>IP Address</th>

<!-- Jinja2 — dynamic data from Python -->
{% for device in devices %}
    <td>{{ device.ip }}</td>
{% endfor %}
```

| Syntax | Language | Purpose |
|---|---|---|
| `<html>`, `<table>`, `<td>` | HTML | Page structure |
| `{% for %}`, `{% endfor %}` | Jinja2 | Loop logic |
| `{{ device.ip }}` | Jinja2 | Display variable value |

### Auto Refresh

```javascript
setTimeout(function() {
    window.location.href = '/';
}, 300000);
```
Reloads the page every 5 minutes (300,000 milliseconds).

### Refresh Button with Cooldown

Prevents users from spamming the refresh button. A 60 second cooldown
prevents excessive port checks that could flood the network with traffic.

### Color Coded Status

```css
.online  { color: green; font-weight: bold; }
.offline { color: red;   font-weight: bold; }
.error   { color: red;   font-weight: bold; }
```

The CSS class is set dynamically from the device status value.

---

## 7. Docker Architecture

### Dockerfile

```dockerfile
FROM python:3.11-slim      # Base image with Python 3.11
WORKDIR /app               # All files go in /app inside container
COPY site-packages/ ...    # Copy pre-installed Python packages
COPY . .                   # Copy all project files
RUN touch offline_devices.txt  # Create empty file to prevent startup crash
EXPOSE 5000                # Document that app uses port 5000
CMD ["python3", "app.py"]  # Command to run when container starts
```

**Why RUN touch offline_devices.txt:**
When poll.py starts up it tries to read `offline_devices.txt`. If that file
doesn't exist Python throws a FileNotFoundError. The `RUN touch` creates an
empty file so the app starts successfully before the first port check runs.

### start.sh

Key Docker run flags:
- `-d` — detached mode, runs in background
- `--network host` — container shares host network, can reach NTP devices
- `--restart unless-stopped` — auto restarts if server reboots
- `--env-file` — passes credentials safely via temporary file

**Why `--network host`:**
By default Docker containers are isolated in their own network. `--network host`
makes the container share the host server's network interfaces — necessary
to reach NTP devices on the enterprise network.

**Why a temp file for credentials:**
Passing credentials directly as `-e PASSWORD=secret` makes them visible in
`docker inspect`. Writing to a temp file and immediately deleting it is more secure.

---

## 8. Key Technical Challenges Solved

### Challenge 1 — Air Gapped Network
**Problem:** No internet access meant `pip install` and `docker pull` failed.

**Solution:**
- Copied Python packages from existing server installation into container
- Used existing local Docker image as base instead of pulling from internet

---

### Challenge 2 — curl Consuming stdin in Bash Loops
**Problem:** When curl ran inside a `while read` loop it consumed the remaining
lines from the input file, causing only the first device to be processed.

**Solution:** Added `</dev/null` to every curl command:
```bash
curl ... </dev/null
```

---

### Challenge 3 — IPv4/IPv6 Dual Stack Peer Resolution
**Problem:** Some devices reported their NTP peers via IPv4, others via IPv6.
The same server appeared as two different addresses causing incorrect client
counts and missing hostname lookups.

**Solution:** Built an IP map from `ntp_peers.json` that maps both IPv4 and
IPv6 addresses to the same canonical IPv4 address.

---

### Challenge 4 — NTP Tally Code Prefixes
**Problem:** NTP association data returns peer IPs with tally code prefixes
(`*192.168.1.10`, `+192.168.1.11`, `x127.127.47.0`) that had to be stripped
before IP matching could work.

**Solution:**
```python
remote = entry.get("remote", "").strip().lstrip("*+x-# ")
```

---

### Challenge 5 — Double Counting NTP Clients
**Problem:** Devices with both IPv4 and IPv6 entries for the same peer were
being counted twice in the NTP Clients column.

**Solution 1:** Only count `sys.peer` entries (tally code `*`).

**Solution 2:** Track already counted servers per device:
```python
already_counted = set()
if resolved not in already_counted:
    client_counts[resolved] += 1
    already_counted.add(resolved)
```

---

### Challenge 6 — Slow Page Loads
**Problem:** Polling 29 devices with multiple API calls each took ~2 minutes
per page load.

**Solution:** Implemented in-memory caching with background refresh:
- Initial poll runs at startup
- Results stored in `cache{}` dictionary
- Every page load reads from cache (~0.02 seconds)
- Background thread refreshes cache every 5 minutes

---

### Challenge 7 — Credentials with Special Characters
**Problem:** Passwords containing special characters were being interpreted
by bash before being passed to Docker, truncating the password.

**Solution:** Write credentials to a temporary file and pass via `--env-file`:
```bash
ENV_FILE=$(mktemp)
echo "NTP_PASS=$NTP_PASSWORD" >> "$ENV_FILE"
docker run --env-file "$ENV_FILE" ...
rm -f "$ENV_FILE"
```

---

### Challenge 8 — TACACS+ After Firmware Upgrade
**Problem:** Major firmware upgrades wiped device configuration including
TACACS+ settings, causing API authentication to fail.

**Solution:** Identified that local admin account always exists as fallback.
Documented upgrade procedure to reconfigure TACACS+ after major version upgrades.
Discovered newer firmware changed minimum TACACS+ timeout from 0 to 1 second.

---

## 9. API Endpoints Used

All endpoints use HTTPS with basic authentication. SSL certificate
verification is disabled because devices use self-signed certificates.

| Endpoint | Method | Data Retrieved |
|---|---|---|
| `/api/v1/system/inventory` | GET | hostname, softwareVer |
| `/api/v1/ntp/assoc` | GET | peer IPs, tally modes, stratum, refID |
| `/api/v1/ntp/sysinfo` | GET | local stratum, local refID |

### NTP Association Response Structure
```json
[
  {
    "remote": "*192.168.1.10",
    "tallyMode": "sys.peer; being polled",
    "refID": ".IRIG.",
    "stratum": 1,
    "reach": "377",
    "offset": "0.337",
    "delay": "5.787",
    "jitter": "0.142",
    "poll": "64"
  }
]
```

### NTP Sysinfo Response Structure
```json
{
  "sysPeer": "192.168.1.10",
  "stratum": 2,
  "refID": "192.168.1.10",
  "sysJitter": "0.142",
  "clkJitter": "0.046"
}
```

---

## 10. Data Flow

### Startup Sequence
```
1. app.py starts
2. Prompts for credentials
3. poll.run_ping_check() — discovers online/offline devices
4. poll.poll_all_devices() — polls all online devices
5. Results stored in cache{}
6. background_poller thread starts (sleeps 5 min then polls)
7. background_ping_check thread starts (sleeps 30 min then checks)
8. Flask starts serving on port 5000
```

### Page Load Sequence
```
Browser → GET / → Flask index() → reads cache{} →
render_template() → Jinja2 fills template → HTML sent to browser
```

### Refresh Sequence
```
User clicks button → JavaScript cooldown check →
GET /refresh → run_ping_check() → poll_all_devices() →
update cache{} → redirect to / → page loads from new cache
```

### CSV Download Sequence
```
User clicks Download CSV → GET /download →
read cache["results"] → build CSV in memory →
send as file attachment → browser downloads file
```

---

## 11. Security Considerations

| Consideration | Implementation |
|---|---|
| Credentials never stored on disk | Read at runtime, stored in memory only |
| Credentials passed to Docker securely | Via temp env file, deleted immediately |
| SSL verification disabled | Necessary for self-signed certs on internal network |
| Only used on trusted internal network | Not designed for public internet exposure |
| TACACS+ for authentication | Enterprise authentication rather than local accounts |
| Refresh rate limiting | 60 second cooldown prevents button spam |
| No passwords in Docker inspect | env-file approach hides credentials |

**Note:** This application is designed for use on a trusted enterprise
internal network. It should not be exposed to the public internet without
additional security hardening including proper SSL certificates, user
authentication on the web interface, and HTTPS enforcement.