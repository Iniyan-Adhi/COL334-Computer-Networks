**# Campus Network Reconnaissance \& Traffic Forensics**



**A hands-on network measurement project: mapping an unfamiliar campus**

**network's topology purely through passive/active external measurement**

**(no credentials, no SNMP, no vulnerability scanning), then hunting for**

**planted anomalies in two days of my own packet captures.**



**Coursework project for \*\*COL334 (Computer Networks), IIT Delhi\*\* —**

**included here as a sample of applied network measurement, traffic**

**analysis, and disciplined reconnaissance methodology.**



**## Skills demonstrated**



**- \*\*Network reconnaissance under strict rules of engagement\*\* — building a**

&#x20; **topology map (routers, adjacencies, hop roles) entirely from traceroute**

&#x20; **and ICMP timing, with an explicit, written boundary between what was**

&#x20; **directly observed and what was inferred.**

**- \*\*Protocol \& traffic analysis\*\* — using `tshark`/Wireshark to parse raw**

&#x20; **`.pcapng` captures, build display filters precise enough to isolate a**

&#x20; **single anomaly out of ordinary background traffic, and read queuing/**

&#x20; **delay behavior off of RTT time-series data.**

**- \*\*Quantitative network performance analysis\*\* — decomposing RTT into**

&#x20; **propagation, transmission, and queuing delay components from ping**

&#x20; **sweeps across varying packet sizes and distances, with model fits and**

&#x20; **sanity checks against theoretical propagation speed.**

**- \*\*Wireless site survey\*\* — multi-location Wi-Fi scanning, channel-overlap**

&#x20; **analysis, and SSID/AP footprint mapping.**

**- \*\*Methodological honesty\*\* — every claim in the writeup is tied to a**

&#x20; **specific piece of evidence, and every finding is paired with at least**

&#x20; **one alternative explanation that couldn't be ruled out from the data**

&#x20; **alone.**



**## Approach**



**- \*\*Path \& topology mapping\*\* — traced the path from my own device out to**

&#x20; **the public internet, then traceroute-mapped 10–15 campus and external**

&#x20; **destinations to build an internal router-adjacency graph, cross-checking**

&#x20; **hop roles against RTT and position-in-path.**

**- \*\*Delay experiments\*\* — isolated propagation, transmission, and queuing**

&#x20; **delay by pinging fixed targets at varying distances and packet sizes,**

&#x20; **and at busy vs. quiet hours.**

**- \*\*Wireless survey\*\* — scanned for SSIDs/APs from multiple campus**

&#x20; **locations to characterize density and channel contention.**

**- \*\*Traffic capture \& forensics\*\* — captured my own device's full,**

&#x20; **unfiltered traffic across six 10-minute windows over two days, then**

&#x20; **built targeted Wireshark filters to isolate specific planted anomalies**

&#x20; **(timing patterns, suspicious hostnames, odd TTLs, protocol misuse) from**

&#x20; **ordinary background noise.**



**## Tools**



**`traceroute` / `tracert` · `ping` · Wireshark / `tshark` / `dumpcap` ·**

**Python (analysis scripts) · `whois`**



**## Repo structure**



**```**

**.**

**├── README.md**

**├── docs/**

**│   └── assignment-handout.pdf**

**├── partA-cartography/**

**│   ├── traceroutes/**

**│   ├── wifi-surveys/**

**│   ├── delay-experiments/**

**│   ├── figures/**

**│   └── report.pdf              # path/topology/delay writeup**

**├── partB-traffic-forensics/**

**│   ├── analysis/                # filter scripts, notes**

**│   └── report.pdf              # capture analysis + anomaly findings**

**│   # raw .pcapng captures intentionally not published — see note below**

**└── scripts/**

&#x20;   **└── analyze\_captures.py**

**```**



**> Raw packet captures and roll-number-tagged submission files are kept out**

**> of this public copy (see notes above on privacy and academic integrity);**

**> `partB-traffic-forensics/report.pdf` contains the write-up and findings**

**> without the underlying capture data.**



**## Context**



**Written as a two-person team project; original submission followed a**

**strict format (filenames, page limits, evidence tagging) required by the**

**course, trimmed here for a cleaner public read.**

