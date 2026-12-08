"""Interface Range Filtering feature.

Converts a list of Cisco switch interfaces into properly formatted
interface range commands. Groups consecutive ports and splits commands
when the maximum number of ranges is reached. Also filters by PoE, VLAN,
and neighboring device model using CDP detail output.
"""
import re


def build_interface_range_commands(interfaces, max_ranges=5):
    """Generate Cisco interface range commands from a list of interfaces."""
    if max_ranges < 1:
        raise ValueError("max_ranges must be at least 1")

    # Validate the interfaces and remove duplicates.
    ports = set()
    for interface in interfaces:
        match = re.fullmatch(r"([A-Za-z]+)(\d+(?:/\d+)+)", interface.strip())
        if not match:
            raise ValueError(f"Invalid interface: {interface}")

        prefix = match.group(1)
        numbers = tuple(int(n) for n in match.group(2).split("/"))
        ports.add((prefix, numbers))

    # Combine consecutive ports on the same module.
    ranges = []
    current_prefix = None
    current_path = None
    start = end = None

    def format_range(prefix, path, first, last):
        name = prefix + "/".join(map(str, (*path, first)))
        return name if first == last else f"{name} - {last}"

    for prefix, numbers in sorted(ports):
        path = numbers[:-1]
        port = numbers[-1]

        if prefix == current_prefix and path == current_path and port == end + 1:
            end = port
        else:
            if current_prefix is not None:
                ranges.append(format_range(current_prefix, current_path, start, end))

            current_prefix = prefix
            current_path = path
            start = end = port

    if current_prefix is not None:
        ranges.append(format_range(current_prefix, current_path, start, end))

    # Split into commands containing no more than max_ranges segments.
    return [
        "interface range " + ", ".join(ranges[i:i + max_ranges])
        for i in range(0, len(ranges), max_ranges)
    ]


def filter_interfaces_by_poe(ports, status):
    """Return interfaces matching the requested PoE operational status."""
    status = status.strip().lower()

    if not status:
        raise ValueError("PoE status cannot be empty")

    # Check each interface's PoE status and keep matching ports.
    return [
        port["interface"]
        for port in ports
        if port["oper"].lower() == status
    ]


def parse_interface_status(output):
    """Read interface and access VLAN columns from `show interfaces status`."""
    lines = output.splitlines()
    header = next(
        (line for line in lines if re.match(
            r"^\s*Port\s+Name\s+Status\s+Vlan\s+Duplex\s+Speed\s+Type",
            line
        )),
        None,
    )
    if header is None:
        return []

    status_start = header.index("Status")
    vlan_start = header.index("Vlan")
    duplex_start = header.index("Duplex")
    ports = []

    for line in lines[lines.index(header) + 1:]:
        interface = line[:header.index("Name")].strip()
        vlan = line[vlan_start:duplex_start].strip()

        if not re.fullmatch(r"[A-Za-z]+\d+(?:/\d+)+", interface):
            continue

        ports.append({
            "interface": interface,
            "status": line[status_start:vlan_start].strip(),
            "vlan": vlan,
        })

    return ports


def validate_vlan_id(vlan):
    """Check that the VLAN ID is within the supported range."""
    value = str(vlan).strip()

    # VLAN IDs must contain only numbers
    if not re.fullmatch(r"[0-9]+", value):
        raise ValueError("VLAN must be a number between 1 and 4094")

    vlan_id = int(value)

    # VLAN IDs must be between 1 and 4094
    if not 1 <= vlan_id <= 4094:
        raise ValueError("VLAN must be a number between 1 and 4094")

    return vlan_id


def filter_interfaces_by_vlan(ports, vlan):
    """Return interfaces on a particular access VLAN, excluding trunks."""
    vlan_id = validate_vlan_id(vlan)

    return [
        port["interface"]
        for port in ports
        if port["vlan"] == str(vlan_id)
    ]


def _short_interface_name(interface):
    """Convert common CDP local-interface names into IOS short form."""
    match = re.fullmatch(
        r"([A-Za-z]+)\s*(\d+(?:/\d+)+)",
        interface.strip()
    )
    if not match:
        return None

    prefix, numbers = match.groups()
    aliases = {
        "gigabitethernet": "Gi",
        "gig": "Gi",
        "gi": "Gi",
        "tengigabitethernet": "Te",
        "ten": "Te",
        "te": "Te",
        "fastethernet": "Fa",
        "fa": "Fa",
        "ethernet": "Eth",
        "eth": "Eth",
    }

    return aliases.get(prefix.lower(), prefix) + numbers


def parse_cdp_neighbors_detail(output):
    """Read local interfaces and models from `show cdp neighbors detail`."""
    neighbors = []
    current = {}

    def save_neighbor():
        if all(key in current for key in ("device_id", "interface", "model")):
            neighbors.append(current.copy())

    for line in output.splitlines():
        device_match = re.match(r"^\s*Device ID:\s*(\S.*?)\s*$", line)

        if device_match:
            save_neighbor()
            current = {"device_id": device_match.group(1)}
            continue

        if not current:
            continue

        platform_match = re.match(r"^\s*Platform:\s*(.+)$", line)

        if platform_match:
            platform = re.split(
                r",\s*Capabilities?:",
                platform_match.group(1),
                flags=re.I
            )[0].strip()

            current["model"] = re.sub(
                r"^cisco\s+",
                "",
                platform,
                flags=re.I
            )
            continue

        interface_match = re.match(r"^\s*Interface:\s*(.+)$", line)

        if interface_match:
            local_interface = interface_match.group(1).split(",", 1)[0].strip()
            shortened = _short_interface_name(local_interface)

            if shortened is not None:
                current["interface"] = shortened

    save_neighbor()
    return neighbors


def filter_interfaces_by_ap_model(neighbors, model):
    """Return local ports whose CDP neighbor platform contains the model text."""
    if not isinstance(model, str) or not model.strip():
        raise ValueError("AP model cannot be empty")

    search = model.strip().casefold()

    return [
        neighbor["interface"]
        for neighbor in neighbors
        if search in neighbor["model"].casefold()
    ]
