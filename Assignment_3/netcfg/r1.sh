#!/bin/bash

set -eu

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <IF_A> <IF_B>"
    exit 1
fi

IF_A="$1"
IF_B="$2"

ip link set "$IF_A" up
ip link set "$IF_B" up

ip addr replace 10.10.1.1/24 dev "$IF_A"
ip addr replace 10.10.2.1/24 dev "$IF_B"


sysctl -w net.ipv4.ip_forward=1 >/dev/null

ip route replace 10.10.0.0/16 via 10.10.2.2 dev "$IF_B"

