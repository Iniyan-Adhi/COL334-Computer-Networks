#!/bin/bash

set -eu

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <IF_C>"
    exit 1
fi

IF_C="$1"

ip link set "$IF_C" up

ip addr replace 10.10.3.10/24 dev "$IF_C"


sysctl -w net.ipv4.ip_forward=0 >/dev/null

ip route replace 10.10.1.0/24 via 10.10.3.1 dev "$IF_C"
ip route replace 10.10.2.0/24 via 10.10.3.1 dev "$IF_C"
ip route replace 10.10.4.0/30 via 10.10.3.1 dev "$IF_C"
