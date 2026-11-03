"""
Show MAC Address Table feature.

Parses Cisco "show mac address-table" output, organizes the entries by
interface, and builds a short summary (totals per VLAN, ports with more
than one MAC address).
"""
import re
from typing import Dict, List

# This pattern matches one line of the MAC table, for example (the AP on our project switch):
#   20    687d.b492.4c4c    DYNAMIC     Gi1/0/1
# It grabs 4 things from each line: the VLAN, the MAC address, the type (DYNAMIC/STATIC) and the port.
_MAC_LINE = re.compile(
    r"^\s*(?P<vlan>\d+|All)\s+"
    r"(?P<mac>[0-9a-fA-F]{4}\.[0-9a-fA-F]{4}\.[0-9a-fA-F]{4})\s+"
    r"(?P<type>\S+)\s+"
    r"(?P<port>\S+)\s*$"
)


def parse_mac_table(output: str) -> List[dict]:
    """Turn "show mac address-table" text into a list of entries.

    Each entry is a dict with vlan, mac, type and port. The switch's own entries
    (VLAN "All", port "CPU", or its VLAN interfaces like Vl100) are skipped
    because they are not devices plugged into the switch.
    """
    # Go through the switch output one line at a time.
    # Headers, dashes and the "Total Mac Addresses" line don't match the pattern, so they get skipped.
    entries = []
    for line in output.splitlines():
        match = _MAC_LINE.match(line)
        if not match:
            continue
        entry = match.groupdict()

        # Skip the switch's own MACs (CPU and Vl SVIs). We only care about
        # what's actually plugged into the ports, like APs and phones.
        if entry["vlan"] == "All" or entry["port"].upper() == "CPU" or entry["port"].startswith("Vl"):
            continue

        # Make every MAC lowercase so it's easier to compare and search later.
        entry["mac"] = entry["mac"].lower()
        entries.append(entry)
    return entries


def interface_sort_key(port: str):
    """Sort interfaces the way a network engineer expects: Gi1/0/2 before Gi1/0/10."""
    # Normal sorting reads text letter by letter, so Gi1/0/10 would come before Gi1/0/2.
    # Here we split "Gi1/0/10" into the name "Gi" and the numbers [1, 0, 10]
    # so the ports get sorted by their actual numbers, just like on the switch.
    name = re.match(r"[A-Za-z-]*", port).group(0)
    numbers = [int(n) for n in re.findall(r"\d+", port)]
    return (name, numbers)


def group_by_port(entries: List[dict]) -> Dict[str, List[dict]]:
    """Group entries by interface, with interfaces in natural order."""
    # Put all the MACs for the same port together. For example, the uplink
    # Te1/0/48 has 8 MACs, so they all go under one Te1/0/48 group.
    groups: Dict[str, List[dict]] = {}
    for entry in entries:
        groups.setdefault(entry["port"], []).append(entry)

    # Return the ports in order: Gi1/0/1, Gi1/0/2, Gi1/0/3 ... Te1/0/48.
    return {port: groups[port] for port in sorted(groups, key=interface_sort_key)}


def summarize_mac_table(entries: List[dict]) -> dict:
    """Count MAC addresses in total and per VLAN, and find ports with more than one MAC."""
    # Count how many MACs are in each VLAN.
    per_vlan: Dict[str, int] = {}
    for entry in entries:
        per_vlan[entry["vlan"]] = per_vlan.get(entry["vlan"], 0) + 1

    groups = group_by_port(entries)
    return {
        # Total number of devices the switch learned on its ports.
        "total_macs": len(entries),
        # VLANs sorted by number (10, 20, 30, 100, 600), not as text.
        "per_vlan": {vlan: per_vlan[vlan] for vlan in sorted(per_vlan, key=int)},
        # A port with more than 1 MAC is usually an uplink, or a phone with a PC plugged into it.
        "multi_mac_ports": {port: len(macs) for port, macs in groups.items() if len(macs) > 1},
    }