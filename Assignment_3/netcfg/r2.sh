#!/bin/bash

set -eu

if [ "$#" -ne 3 ]; then
    echo "Usage: $0 <IF_B> <IF_C> <IF_D>"
    exit 1
fi

IF_B="$1"
IF_C="$2"
IF_D="$3"

ip link set "$IF_B" up
ip link set "$IF_C" up
ip link set "$IF_D" up

ip addr replace 10.10.2.2/24 dev "$IF_B"
ip addr replace 10.10.3.1/24 dev "$IF_C"
ip addr replace 10.10.4.1/30 dev "$IF_D"


sysctl -w net.ipv4.ip_forward=1 >/dev/null

sysctl -w "net.ipv4.conf.${IF_B}.rp_filter=2" >/dev/null   # client requests arrive here but the route back to the client goes via Link D

ip route replace 10.10.1.0/24 via 10.10.2.1 dev "$IF_B"
ip route replace 10.10.1.10/32 via 10.10.4.2 dev "$IF_D"
