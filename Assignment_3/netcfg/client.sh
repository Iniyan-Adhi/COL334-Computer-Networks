#!/bin/bash

set -eu

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <IF_A> <IF_D>"
    exit 1
fi

IF_A="$1"
IF_D="$2"

ip link set "$IF_A" up
ip link set "$IF_D" up

ip addr replace 10.10.1.10/24 dev "$IF_A"
ip addr replace 10.10.4.2/30 dev "$IF_D"


sysctl -w net.ipv4.ip_forward=0 >/dev/null

sysctl -w "net.ipv4.conf.${IF_D}.rp_filter=2" >/dev/null   # server replies arrive here but the route to the server goes via LAN A

ip route replace 10.10.2.0/24 via 10.10.1.1 dev "$IF_A"
ip route replace 10.10.3.0/24 via 10.10.1.1 dev "$IF_A"
