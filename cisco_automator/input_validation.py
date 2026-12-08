"""Input validation for Cisco device addresses."""

import ipaddress
import re


def is_valid_device_address(address):
    # Check if the address is empty
    address = address.strip()

    if not address:
        return False

    # Accept valid IPv4 addresses
    try:
        ipaddress.IPv4Address(address)
        return True
    except ValueError:
        pass

    # Reject invalid numeric IP addresses
    if re.fullmatch(r"[0-9.]+", address):
        return False

    # Allow valid device hostnames
    if len(address) > 253:
        return False

    labels = address.split(".")
    hostname_pattern = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"

    return all(re.fullmatch(hostname_pattern, label) for label in labels)


def is_valid_mac_address(address):
    # Accept common MAC address formats
    address = address.strip()

    patterns = [
        r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}",
        r"(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2}",
        r"(?:[0-9A-Fa-f]{4}\.){2}[0-9A-Fa-f]{4}",
        r"[0-9A-Fa-f]{12}",
    ]

    return any(re.fullmatch(pattern, address) for pattern in patterns)