"""
Show Interface Status feature.

Uses Cisco "show interfaces status" output and builds a quick summary:
how many ports are up, down, disabled or err-disabled, which devices are
connected, and how many ports are free to use.
"""
from typing import Dict, List

# The columns in "show interfaces status", in the order the switch prints them.
_COLUMNS = ["Port", "Name", "Status", "Vlan", "Duplex", "Speed", "Type"]

# Statuses that mean something is wrong with the port and needs a look.
PROBLEM_STATUSES = ("err-disabled", "suspended", "inactive")


def parse_interface_status(output: str) -> List[dict]:
    """Turn "show interfaces status" text into a list of ports.

    Each port is a dict with port, name, status, vlan, duplex, speed and type.
    """
    lines = output.splitlines()

    # Find the header line ("Port  Name  Status  Vlan ...") so we know where each column starts.
    # The Name column can be empty or have spaces in it (like "Sales Phone"), so we cut each line
    # by column position instead of splitting on spaces.
    header_index = next((i for i, line in enumerate(lines) if line.startswith("Port") and "Status" in line and "Vlan" in line), None)
    if header_index is None:
        return []
    header = lines[header_index]
    starts = [header.index(col) for col in _COLUMNS]

    ports = []
    for line in lines[header_index + 1:]:
        # Skip empty lines and anything that doesn't start with a port name (like the switch prompt).
        if not line.strip() or not line[0].isalpha() or line.endswith("#"):
            continue
        values = {}
        for i, col in enumerate(_COLUMNS):
            end = starts[i + 1] if i + 1 < len(starts) else len(line)
            values[col.lower()] = line[starts[i]:end].strip()

        # Duplex and Speed are lined up to the right, so a value can spill into the column before it.
        # Splitting the last part of the line on spaces fixes that.
        tail = line[starts[_COLUMNS.index("Vlan")]:].split(None, 3)
        if len(tail) == 4:
            values["vlan"], values["duplex"], values["speed"], values["type"] = tail
        ports.append(values)
    return ports


def summarize_interface_status(ports: List[dict]) -> dict:
    """Count ports by status and VLAN, and pull out the ones we care about when troubleshooting."""
    by_status: Dict[str, int] = {}
    by_vlan: Dict[str, int] = {}
    for port in ports:
        by_status[port["status"]] = by_status.get(port["status"], 0) + 1
        by_vlan[port["vlan"]] = by_vlan.get(port["vlan"], 0) + 1

    return {
        "total_ports": len(ports),
        # How many ports are up, down, shut, err-disabled, etc.
        "by_status": by_status,
        # How many ports are in each VLAN (trunks show up as "trunk").
        "by_vlan": by_vlan,
        # Ports that are up, with their description, so we can see what's plugged in where.
        "connected": [p for p in ports if p["status"] == "connected"],
        # Ports that need attention (err-disabled is the big one, usually port security or BPDU guard).
        "problem_ports": [p for p in ports if p["status"] in PROBLEM_STATUSES],
        # Free ports we can use for a new AP or phone.
        "free_ports": [p["port"] for p in ports if p["status"] == "notconnect"],
    }