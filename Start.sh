#!/bin/bash
read -rp "Username: " NTP_USERNAME
read -rsp "Password: " NTP_PASSWORD && echo
 
ENV_FILE=$(mktemp)
echo "NTP_USER=$NTP_USERNAME" > "$ENV_FILE"
echo "NTP_PASS=$NTP_PASSWORD" >> "$ENV_FILE"
 
docker run -d \
  --network host \
  --name ntp-dashboard \
  --restart unless-stopped \
  --env-file "$ENV_FILE" \
  ntp-dashboard
 
rm -f "$ENV_FILE"
 
echo "Dashboard running at http://$(hostname -I | awk '{print $1}'):5000"
