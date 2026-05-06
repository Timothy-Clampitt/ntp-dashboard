from flask import Flask, render_template, Response, redirect
import poll
import getpass
import os
import csv
import io
from datetime import datetime
import threading
import time

app = Flask(__name__)

USERNAME = os.getenv("NTP_USER") or input("Username: ")
PASSWORD = os.getenv("NTP_PASS") or getpass.getpass("Password: ")

# Run ping check once at startup
poll.run_ping_check()

cache = {
    "results": [],
    "last_updated": "Never"
}

cache["results"] = poll.poll_all_devices(USERNAME, PASSWORD)
cache["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def background_poller():
    while True:
        time.sleep(300)
        print("Background poll running...")
        cache["results"] = poll.poll_all_devices(USERNAME, PASSWORD)
        cache["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"Cache updated at {cache['last_updated']}")

def background_ping_check():
    while True:
        time.sleep(1800)
        print("Running scheduled port check...")
        poll.run_ping_check()

threading.Thread(target=background_poller, daemon=True).start()
threading.Thread(target=background_ping_check, daemon=True).start()

@app.route("/")
def index():
    return render_template("index.html",
        devices=cache["results"],
        last_updated=cache["last_updated"])

@app.route("/refresh")
def refresh():
    poll.run_ping_check()
    cache["results"] = poll.poll_all_devices(USERNAME, PASSWORD)
    cache["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return redirect("/")

@app.route("/download")
def download():
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["ip", "hostname", "softwareVer", "localStratum", "localRef", "status", "peer", "refID", "clientCount"])
    writer.writeheader()
    writer.writerows(cache["results"])
    timestamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
    filename = f"ntp_report_{timestamp}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)