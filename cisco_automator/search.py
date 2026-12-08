"""
Search utilities for locating interfaces associated with MAC or IP addresses.

This module contains parsing helpers and a single high-level function
`find_interfaces(...)` that iterates through a list of devices and attempts to
discover where a target IP or MAC appears. Typical workflow implemented:

- Given a target IP: run `show ip arp <ip>` on each device to locate the MAC
  and (if available) the interface. If the ARP output does not include the
  interface, fall back to searching the MAC address table using
  `show mac address-table address <mac>`.
- Given a target MAC: run `show mac address-table address <mac>` and parse
  the resulting table for interface entries.

The parsers included are intentionally conservative and heuristic-based to
work with common IOS output formats; they may need adjustments for other
platforms or atypical device configurations.

Public API:
- find_interfaces(devices, username, password, targets, device_type='cisco_ios', secret=None, progress_callback=None)

Return value:
List of dicts with fields: device, target, found_mac, interface, via, raw_output
"""
import re
from typing import List, Dict

from . import core


MAC_RE = re.compile(
    r"([0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}|[0-9A-Fa-f]{12}|(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2})"
)
IP_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _is_ip(s: str) -> bool:
    """Return True if the provided string looks like an IPv4 address.

    The check is intentionally simple (regex-based) because the input may
    contain extra characters; callers trim whitespace first.
    """
    return bool(IP_RE.match(s.strip()))


def _is_mac(s: str) -> bool:
    """Return True if the string contains a MAC address in a known format.

    We accept several common MAC formats (xxxx.yyyy.zzzz, 12 hex digits, or
    colon-separated) and use a simple regex to detect them.
    """
    return bool(MAC_RE.search(s))


def _normalize_mac(s: str) -> str:
    s = s.strip()
    m = MAC_RE.search(s)
    if not m:
        return s
    mac = m.group(0)
    # normalize to xxxx.yyyy.zzzz (common Cisco style)
    hexs = re.sub(r"[^0-9A-Fa-f]", "", mac).lower()
    if len(hexs) == 12:
        return f"{hexs[0:4]}.{hexs[4:8]}.{hexs[8:12]}"
    return mac


def _extract_interface_from_line(line: str) -> str:
    """Try to find an interface token in a line of command output.

    Heuristic: look for token containing '/' (e.g., Gi1/0/1) or known interface name prefixes.
    """
    # Split the line into whitespace-separated tokens and examine tokens from
    # right-to-left since interface names often appear toward the end of the
    # line in MAC/ARP outputs. We look first for tokens with '/' (Gi1/0/1,
    # etc.) and then for common textual prefixes.
    tokens = line.split()
    for t in reversed(tokens):
        if '/' in t and any(ch.isdigit() for ch in t):
            return t.strip()
        # VLAN interfaces in some outputs are shown as Vl<id> (e.g. Vl110)
        m_vlan = re.match(r'^(Vl|Vlan)(\d+)', t, re.IGNORECASE)
        if m_vlan:
            # Normalize to the full 'Vlan<id>' spelling used in IOS config
            return f"Vlan{m_vlan.group(2)}"
        if re.match(r'^(GigabitEthernet|FastEthernet|TenGigabitEthernet|Ethernet|Gig|Fa|Te|Gi)\w*', t):
            return t.strip()
    return ''


def _parse_mac_table(output: str, target_mac: str) -> List[str]:
    # Scan mac address-table output line-by-line and collect interface tokens
    # for lines that include the target MAC. Instead of doing a substring
    # comparison (which fails when the device uses a different MAC
    # formatting like colons vs dots), extract any MACs present on the line
    # using the MAC_RE regex and normalize both the extracted MAC and the
    # target MAC before comparing.
    interfaces = []
    target_norm = _normalize_mac(target_mac)
    for line in output.splitlines():
        for m in MAC_RE.finditer(line):
            mac_in_line = _normalize_mac(m.group(0))
            if mac_in_line.lower() == target_norm.lower():
                iface = _extract_interface_from_line(line)
                if iface:
                    interfaces.append(iface)
                break
    return interfaces


def _parse_arp(output: str) -> Dict[str, str]:
    """Parse show ip arp output lines mapping ip -> (mac, interface) where possible.

    Returns dict ip->(mac,interface) strings.
    """
    # Return a mapping of ip -> (mac, interface) for lines containing both
    # an IP and a MAC address. ARP outputs vary by platform; this parser is
    # intentionally simple but works for common IOS formats like:
    #   Internet  10.0.0.5            0   0011.2233.4455  ARPA   GigabitEthernet1/0/1
    res = {}
    for line in output.splitlines():
        # naive parse: look for an IP then a MAC and maybe an interface
        ip_match = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", line)
        mac_match = MAC_RE.search(line)
        if ip_match and mac_match:
            ip = ip_match.group(1)
            mac = _normalize_mac(mac_match.group(0))
            iface = _extract_interface_from_line(line)
            res[ip] = (mac, iface)
    return res


def find_interfaces(devices: List[str], username: str, password: str, targets: List[str], device_type: str = 'cisco_ios', secret: str = None, progress_callback=None) -> List[Dict]:
    """
    Search the supplied devices for the given targets (IP or MAC strings).

    Returns a list of matches with fields: device, target, found_mac, interface, via ('mac'|'ip'), raw_output
    """
    matches = []
    norm_targets = []
    for t in targets:
        t = t.strip()
        if not t:
            continue
        if _is_ip(t):
            norm_targets.append({'type': 'ip', 'value': t})
        elif _is_mac(t):
            norm_targets.append({'type': 'mac', 'value': _normalize_mac(t)})
        else:
            # if unclear, include as-is and try both methods
            norm_targets.append({'type': 'unknown', 'value': t})

    for dev in devices:
        # Let the caller/UI know which device we're working on.
        if progress_callback:
            progress_callback(f"Checking device {dev}")

        for t in norm_targets:
            # If the target is an IP (or unknown) first try to resolve the MAC
            # via the device's ARP table. If an interface is present in the ARP
            # line we can return it immediately; otherwise fall back to
            # searching the MAC address-table.
            if t['type'] == 'ip' or t['type'] == 'unknown':
                out = core.run_command_on_device(dev, username, password, f"show ip arp {t['value']}", device_type=device_type, secret=secret)
                if out and not out.startswith('ERROR'):
                    arp_map = _parse_arp(out)
                    if t['value'] in arp_map:
                        mac, iface = arp_map[t['value']]
                        if iface:
                            # Found interface directly in ARP output.
                            matches.append({'device': dev, 'target': t['value'], 'found_mac': mac, 'interface': iface, 'via': 'ip', 'raw_output': out})
                        else:
                            # No interface in ARP line: query the MAC address-table
                            mac_norm = mac
                            out2 = core.run_command_on_device(dev, username, password, f"show mac address-table address {mac_norm}", device_type=device_type, secret=secret)
                            # Some IOS variants don't accept the 'address' argument
                            # or format MACs differently; if no useful output is
                            # returned try a pipe/include form as a fallback.
                            if (not out2 or out2.startswith('ERROR')):
                                out2 = core.run_command_on_device(dev, username, password, f"show mac address-table | include {mac_norm}", device_type=device_type, secret=secret)
                            if out2 and not out2.startswith('ERROR'):
                                ifaces = _parse_mac_table(out2, mac_norm)
                                for ifc in ifaces:
                                    matches.append({'device': dev, 'target': t['value'], 'found_mac': mac_norm, 'interface': ifc, 'via': 'ip->mac-table', 'raw_output': out2})
                                    if progress_callback:
                                        try:
                                            progress_callback(f"Found {ifc} on {dev} for target {t['value']}")
                                        except Exception:
                                            pass

            # If the target is a MAC (or unknown), search the MAC table directly.
            if t['type'] == 'mac' or t['type'] == 'unknown':
                mac = t['value']
                out = core.run_command_on_device(dev, username, password, f"show mac address-table address {mac}", device_type=device_type, secret=secret)
                if (not out or out.startswith('ERROR')):
                    out = core.run_command_on_device(dev, username, password, f"show mac address-table | include {mac}", device_type=device_type, secret=secret)
                if out and not out.startswith('ERROR'):
                    # Provide some raw output to the caller for debugging so
                    # users can see why parsing may have failed for a known
                    # MAC. Limit size to avoid overwhelming the UI.
                    if progress_callback:
                        try:
                            progress_callback(f"mac-table output from {dev}:\n" + out[:4000])
                        except Exception:
                            pass

                    ifaces = _parse_mac_table(out, mac)
                    # If parsing returned nothing, try a broader query and
                    # include the full table as a last-resort fallback.
                    if not ifaces:
                        out_full = core.run_command_on_device(dev, username, password, "show mac address-table", device_type=device_type, secret=secret)
                        if out_full and not out_full.startswith('ERROR'):
                            if progress_callback:
                                try:
                                    progress_callback(f"mac-table full output from {dev}:\n" + out_full[:4000])
                                except Exception:
                                    pass
                            ifaces = _parse_mac_table(out_full, mac)

                    for ifc in ifaces:
                        matches.append({'device': dev, 'target': t['value'], 'found_mac': mac, 'interface': ifc, 'via': 'mac', 'raw_output': out})
                        if progress_callback:
                            try:
                                progress_callback(f"Found {ifc} on {dev} for target {t['value']}")
                            except Exception:
                                pass

    return matches
