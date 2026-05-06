import requests
import urllib3
import socket
import json

# In memory cache of devices seen online this session
session_cache = {}

# Replace with your actual GNSS server IPs
GNSS_SERVERS = [
    "192.168.1.10",
    "192.168.1.11",
    "192.168.1.12",
    "192.168.1.13"
]

# Disable SSL warning (same as curl -k)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def check_online(ip):
    import socket
    try:
        sock = socket.create_connection((ip, 443), timeout=2)
        sock.close()
        return True
    except:
        return False

def run_ping_check():
    print("Running port check...")
    online = []
    offline = []
    with open("devices.txt") as f:
        for line in f:
            ip = line.strip()
            if ip and not ip.startswith("#"):
                if check_online(ip):
                    print(f"ONLINE {ip}")
                    online.append(ip)
                else:
                    print(f"OFFLINE {ip}")
                    offline.append(ip)
    with open("online_devices.txt", "w") as f:
        for ip in online:
            f.write(ip + "\n")
    with open("offline_devices.txt", "w") as f:
        for ip in offline:
            f.write(ip + "\n")
    print(f"Port check complete. {len(online)} online, {len(offline)} offline.")

def load_peers():
    try:
        with open("ntp_peers.json") as f:
            return json.load(f)
    except:
        return []

def lookup_peer(ip, peer_list):
    # Return N/A immediately if already N/A
    if not ip or ip == "N/A":
        return "N/A"
    # Strip leading/trailing spaces and * or + characters
    clean_ip = ip.strip().lstrip("*+ ")
    for peer in peer_list:
        if clean_ip == peer.get("ipv4") or clean_ip == peer.get("ipv6"):
            return peer.get("hostname", clean_ip)
    return clean_ip

def get_ntp_assoc(ip, username, password):
    try:
        r = requests.get(
            f"https://{ip}/api/v1/ntp/assoc",
            auth=(username, password),
            verify=False,
            timeout=10
        )
        data = r.json()

        if not data:
            return {"peer": "N/A", "stratum": "N/A", "refID": "N/A"}

        # First pass - look for sys.peer entry
        for entry in data:
            remote = entry.get("remote", "").strip().lstrip("*+x-# ")
            stratum = entry.get("stratum", 16)
            refID = entry.get("refID", "N/A").strip(".")
            tallyMode = entry.get("tallyMode", "")
            if remote.startswith("127."):
                continue
            if "sys.peer" in tallyMode:
                if refID and refID[0].isdigit():
                    refID = "NTP"
                return {
                    "peer": remote,
                    "stratum": stratum,
                    "refID": refID
                }
        # Second pass - fall back to any valid entry
        for entry in data:
            remote = entry.get("remote", "").strip().lstrip("*+x-# ")
            stratum = entry.get("stratum", 16)
            refID = entry.get("refID", "N/A").strip(".")
            tallyMode = entry.get("tallyMode", "")
            if remote.startswith("127."):
                continue
            if "reject" in tallyMode:
                continue
            if stratum == 16:
                continue
            if refID and refID[0].isdigit():
                refID = "NTP"
            return {
                "peer": remote,
                "stratum": stratum,
                "refID": refID
            }

        first = data[0]
        refID = first.get("refID", "N/A").strip(".")
        if refID and refID[0].isdigit():
            refID = "NTP"
        return {
            "peer": "N/A",
            "stratum": first.get("stratum", "N/A"),
            "refID": refID
        }

    except Exception as e:
        print(f"get_ntp_assoc error for {ip}: {e}")
        pass
    return {"peer": "N/A", "Stratum": "N/A", "refID": "N/A"}

def get_local_sysinfo(ip, username, password):
    try:
        r = requests.get(
            f"https://{ip}/api/v1/ntp/sysinfo",
            auth=(username, password),
            verify=False,
            timeout=10
        )
        data = r.json()
        stratum = data.get("stratum", "N/A")
        refID = data.get("refID", "N/A")

        # If refID start with . it's a source type like .IRIG. .GNSS>
        clean_ref = refID.strip(".")

        # If refID looks like an IP address it's a stratum 2+ device
        if clean_ref and clean_ref[0].isdigit():
            local_ref = "NTP"
        # If it's a known time reference show it directly
        elif clean_ref in ("IRIG", "GNSS", "GPS", "PPS", "NTP"):
            local_ref = clean_ref
        # If it's any other non-empty string show it
        elif clean_ref and clean_ref != "N/A":
            local_ref = clean_ref
        else:
            local_ref = "N/A"

        return {
            "stratum": stratum,
            "localRef": local_ref
        }
    except:
        return {"stratum": "N/A", "localRef": "N/A"}

def poll_device(ip, username, password, peer_list):
    try:
        r = requests.get(
            f"https://{ip}/api/v1/system/inventory",
            auth=(username, password),
            verify=False,
            timeout=10
        )
        d = r.json()
        assoc = get_ntp_assoc(ip, username, password)
        peer_hostname = lookup_peer(assoc["peer"], peer_list)
        sysinfo = get_local_sysinfo(ip, username, password)

        # Override refID and stratum for GNSS server
        if ip in GNSS_SERVERS:
            result = {
                "ip": ip,
                "hostname": d.get("hostname", "N/A"),
                "softwareVer": d.get("softwareVer", "N/A"),
                "localStratum": 0,
                "status": "online",
                "localRef": "GNSS",
                "peer": "N/A",
                "refID": "N/A",
            }
        else:
            result = {
                "ip": ip,
                "hostname": d.get("hostname", "N/A"),
                "softwareVer": d.get("softwareVer", "N/A"),
                "localStratum": sysinfo["stratum"],
                "status": "online",
                "localRef": sysinfo["localRef"],
                "peer": peer_hostname,
                "refID": assoc["refID"],
            }

        # Save to seesion cache
        session_cache[ip] = result
        return result

    except Exception as e:
        print(f"ERROR polling {ip}: {e}")
        # If device was seen online before show as offline
        if ip in session_cache:
            offline = session_cache[ip].copy()
            offline["status"] = "offline"
            return offline
        return None

def build_client_map(all_ips, username, password):
    # Load peer list to map IPv4/IPv6 to same server
    peer_list = load_peers()

    # Build reverse lookup - both IPv4 and IPv6 map to IPv4
    ip_map = {}
    for peer in peer_list:
        ipv4 = peer.get("ipv4", "")
        ipv6 = peer.get("ipv6", "")
        if ipv4: ip_map[ipv4] = ipv4
        if ipv6: ip_map[ipv6] = ipv4

    client_counts = {ip: 0 for ip in all_ips}

    for ip in all_ips:
        try:
            url = "https://" + ip + "/api/v1/ntp/assoc"
            r = requests.get(url, auth=(username, password),
                verify=False, timeout=10)
            data = r.json()
            for entry in data:
                remote_raw = entry.get("remote", "")
                # Only count active sync source (starts with *)
                if not remote_raw.strip().startswith("*"):
                    continue
                remote = remote_raw.strip().lstrip("*+x-# ")
                resolved = ip_map.get(remote, remote)
                if resolved in client_counts and resolved not in already_counted:
                    client_counts[resolved] += 1
        except:
            pass
    return client_counts

def poll_all_devices(username, password):
    peer_list = load_peers()
    results = []
    online_ips = []

    # First pass - collect online IPs
    with open("online_devices.txt") as f:
        for line in f:
            ip = line.strip()
            if ip and not ip.startswith("#"):
                online_ips.append(ip)

    # Build client map before polling
    client_counts = build_client_map(online_ips, username, password)

    # Second pass - poll each device
    for ip in online_ips:
        result = poll_device(ip, username, password, peer_list)
        if result:
            result["clientCount"] = client_counts.get(ip, 0)
            results.append(result)

    # Add offline devices
    try:
        with open("offline_devices.txt") as f:
            for line in f:
                ip = line.strip()
                if ip and not ip.startswith("#"):
                    if ip in session_cache:
                        offline = session_cache[ip].copy()
                        offline["status"] = "offline"
                        offline["clientCount"] = 0
                        results.append(offline)
    except:
        pass

    return results