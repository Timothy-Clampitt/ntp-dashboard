# NTP Device Dashboard

A network monitoring dashboard built with Python and Flask that polls 
Microchip NTP synchronization servers via REST API and displays their 
status in a real-time web dashboard.

Built to solve a real operational problem — providing a single pane of 
glass view of all NTP devices across the network including peering 
relationships, stratum levels, time references and client counts.

---

## Features

- Automatic TCP port scanning to discover online/offline devices
- REST API polling of each device for status information
- In-memory caching for instant page loads (~0.02 seconds)
- Auto refreshes device data every 5 minutes in background
- Port check runs every 30 minutes in background
- Manual refresh button with 60 second cooldown
- Offline device tracking — devices that go offline stay visible
- Color coded status (green = online, red = offline/error)
- Clickable IP addresses link directly to device web interface
- One click CSV export for reporting
- Containerized with Docker for easy deployment
- Survives SSH disconnection — runs persistently in background

---

## Dashboard Columns

| Column | Description |
|---|---|
| IP Address | Device IP — clickable link to device web UI |
| Hostname | Device hostname from API |
| Software Version | Current firmware version |
| Stratum | NTP stratum level of the local device |
| Status | Online / Offline / Error |
| Clock Source | Local time reference (IRIG, GNSS, NTP) |
| NTP Peer | Hostname of the device's active sync source |
| Peer Source | Time reference of the active peer (IRIG, GNSS, NTP) |
| NTP Clients | Number of devices actively syncing from this server |

---

## Tech Stack

| Technology | Purpose |
|---|---|
| Python 3.11 | Core application language |
| Flask 3.0 | Web framework |
| Docker | Containerization |
| Jinja2 | HTML templating |
| Requests | HTTP API calls |
| Threading | Background cache refresh |

---

## Project Structure

```
network-dashboard/
├── app.py              # Flask web server and caching
├── poll.py             # Device polling and data collection
├── Dockerfile          # Container build instructions
├── start.sh            # Launch script
├── requirements.txt    # Python dependencies
├── devices.txt         # Master list of NTP device IPs
├── ntp_peers.json      # IPv4/IPv6 to hostname mapping
├── README.md           # This file
├── TECHNICAL.md        # Detailed technical documentation
└── templates/
    └── index.html      # Dashboard web page
```

---

## Prerequisites

- Docker installed on your Linux server
- Network access to NTP devices on port 443 (HTTPS)
- Valid credentials for NTP device REST API
- Python 3.11 Docker image available

---

## Setup

**1. Clone the repository:**
```bash
git clone https://github.com/yourusername/ntp-dashboard.git
cd ntp-dashboard
```

**2. Add your NTP device IPs to `devices.txt`:**
```
# One IP per line, lines starting with # are ignored
192.168.1.10
192.168.1.11
192.168.1.12
```

**3. Add peer mappings to `ntp_peers.json`:**
```json
[
    {
        "ipv4": "192.168.1.10",
        "ipv6": "2001:db8::1",
        "hostname": "ntp-server-01"
    }
]
```

**4. Update GNSS server IPs in `poll.py`:**
```python
GNSS_SERVERS = [
    "192.168.1.10",
    "192.168.1.11"
]
```

**5. Install Python dependencies into site-packages folder:**
```bash
mkdir site-packages
pip install flask requests urllib3 dnspython -t site-packages/
```

**6. Build the Docker image:**
```bash
docker build -t ntp-dashboard .
```

**7. Launch the dashboard:**
```bash
bash start.sh
```

You will be prompted for your NTP device credentials once. The dashboard 
will then be accessible at:
```
http://<your-server-ip>:5000
```

---

## Usage

### Starting the Dashboard
```bash
bash start.sh
```
Enter your username and password when prompted. The app will:
1. Run a port check to discover online devices
2. Poll all online devices via REST API
3. Cache results and start Flask web server
4. Begin background refresh every 5 minutes

### Stopping the Dashboard
```bash
docker stop ntp-dashboard
docker rm ntp-dashboard
```

### Restarting After Password Change
```bash
docker stop ntp-dashboard
docker rm ntp-dashboard
bash start.sh
```

### Rebuilding After Code Changes
```bash
docker stop ntp-dashboard
docker rm ntp-dashboard
docker build --no-cache -t ntp-dashboard .
bash start.sh
```

### Quick File Update Without Full Rebuild
```bash
docker cp poll.py ntp-dashboard:/app/poll.py
docker restart ntp-dashboard
```

---

## Configuration

### devices.txt
Master list of all NTP device IPs to monitor. One IP per line.
Lines starting with `#` are treated as comments.

### ntp_peers.json
Maps IPv4 and IPv6 addresses to hostnames for NTP peer display.
Required for correct NTP Peer column display when devices use
dual-stack IPv4/IPv6 peering.

### GNSS_SERVERS in poll.py
List of IP addresses for GNSS reference servers. These devices
always display hardcoded values (stratum 0, Clock Source GNSS)
regardless of API response.

---

## API Endpoints Used

| Endpoint | Data Retrieved |
|---|---|
| `GET /api/v1/system/inventory` | Hostname, software version |
| `GET /api/v1/ntp/assoc` | Peer associations, tally codes, stratum |
| `GET /api/v1/ntp/sysinfo` | Local stratum, local time reference |

---

## Important Notes

### Password Expiry
Credentials are stored in memory only. When your password expires
the container must be relaunched with new credentials.

### Port Access
Port 5000 must be open on the server firewall:
```bash
sudo iptables -A INPUT -p tcp --dport 5000 -j ACCEPT
sudo iptables-save > /etc/sysconfig/iptables
```

### SSL Certificates
NTP devices use self-signed SSL certificates. The application
disables SSL verification which is acceptable on a trusted
internal network.

---

## Security Notes

- Credentials are entered at runtime and never stored on disk
- Credentials are passed to Docker via temporary file deleted immediately after launch
- SSL certificate verification disabled for self-signed certificates
- Designed for use on trusted internal networks only
- Refresh button has 60 second cooldown to prevent network flooding

---

## Troubleshooting

| Issue | Solution |
|---|---|
| Dashboard shows all offline | Password likely expired — relaunch with new credentials |
| Browser cant reach page | Check port 5000 is open in firewall |
| Device shows N/A for all fields | Check API credentials are correct for that device |
| NTP Peer shows IP not hostname | Add device to `ntp_peers.json` |
| Docker build fails | Ensure site-packages folder is populated |
| Container wont restart | Check image exists with `docker images` |

---

## Author

Network Engineer | Aspiring DevOps Engineer

## License

MIT