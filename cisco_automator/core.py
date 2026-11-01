"""
Core networking functions using netmiko for Cisco devices.

Provides helpers to read device lists and run commands, saving outputs to files.
"""
import os
import time
import logging
import re
from typing import List

try:
    from netmiko import ConnectHandler
except Exception:  # keep import error friendly for users without netmiko installed
    ConnectHandler = None

LOG = logging.getLogger(__name__)


def read_device_file(path: str) -> List[str]:
    """Read a plain text file with one IP per line and return a list of IPs.

    Empty lines and lines starting with # are ignored.
    """
    ips = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            ips.append(s)
    return ips


def _sanitize_cmd_name(cmd: str) -> str:
    return cmd.replace(" ", "_").replace("/", "_")[:60]


def run_command_on_device(ip: str, username: str, password: str, command: str, device_type: str = "cisco_ios", secret: str = None) -> str:
    """Connect to a single device and run a command. Returns the output or an error string.
    """
    if ConnectHandler is None:
        return "ERROR: netmiko not installed"

    device = {
        "device_type": device_type,
        "host": ip,
        "username": username,
        "password": password,
    }
    if secret:
        # netmiko accepts 'secret' in the device dict for enable mode
        device["secret"] = secret

    try:
        conn = ConnectHandler(**device)
        # If secret was provided, attempt to enter enable mode
        try:
            if secret:
                conn.enable()
        except Exception:
            # ignore enable failures and continue to attempt the command
            LOG.exception("Failed to enter enable mode on %s", ip)

        output = conn.send_command(command)
        conn.disconnect()
        return output
    except Exception as exc:
        LOG.exception("Error connecting to %s", ip)
        return f"ERROR connecting to {ip}: {exc}"


def run_commands_on_devices(ips: List[str], username: str, password: str, commands: List[str], output_dir: str = "outputs", progress_callback=None, enable_secret: str = None) -> None:
    """Run a list of commands on a set of devices and save outputs to files.

    - ips: list of IP address strings
    - commands: list of command strings
    - output_dir: directory to write outputs into (created if missing)
    - progress_callback: optional callable(message: str) invoked with progress messages
    """
    os.makedirs(output_dir, exist_ok=True)
    for ip in ips:
        for cmd in commands:
            msg = f"{time.strftime('%Y-%m-%d %H:%M:%S')} - {ip} - running: {cmd}"
            if progress_callback:
                try:
                    progress_callback(msg)
                except Exception:
                    pass
            LOG.info(msg)

            output = run_command_on_device(ip, username, password, cmd, secret=enable_secret)

            name = _sanitize_cmd_name(cmd)
            filename = os.path.join(output_dir, f"{ip}_{name}.txt")
            try:
                with open(filename, "w", encoding="utf-8") as fh:
                    fh.write(f"# Host: {ip}\n# Command: {cmd}\n# Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                    fh.write(output)
                if progress_callback:
                    progress_callback(f"Wrote {filename}")
            except Exception as exc:
                LOG.exception("Failed writing output for %s %s", ip, cmd)
                if progress_callback:
                    progress_callback(f"ERROR writing {filename}: {exc}")


# ---------------------------------------------------------------------------
# Show Power Inline feature
# ---------------------------------------------------------------------------

# Matches one port line of "show power inline", for example:
# Gi1/0/1   auto   on         30.0    C9130AXI-B          4     60.0
# Device names can contain spaces (e.g. "Ieee PD"), so that part is matched loosely.
_POWER_LINE = re.compile(
    r"^(?P<interface>[A-Za-z]+\d\S*)\s+"
    r"(?P<admin>\S+)\s+"
    r"(?P<oper>\S+)\s+"
    r"(?P<power>\d+(?:\.\d+)?)\s+"
    r"(?P<device>.+?)\s+"
    r"(?P<poe_class>\S+)\s+"
    r"(?P<max>\d+(?:\.\d+)?)\s*$"
)


def parse_power_inline(output: str) -> List[dict]:
    """Turn the text of "show power inline" into a list of dictionaries, one per port.

    Lines that are not port lines (headers, dashes, the module summary) are skipped.
    """
    ports = []
    for line in output.splitlines():
        match = _POWER_LINE.match(line.strip())
        if match:
            port = match.groupdict()
            port["power"] = float(port["power"])
            port["max"] = float(port["max"])
            ports.append(port)
    return ports


def summarize_power_inline(ports: List[dict]) -> dict:
    """Count the ports and add up the power from parse_power_inline() results."""
    powered = [p for p in ports if p["oper"].lower() == "on"]
    problems = [p for p in ports if p["oper"].lower() in ("faulty", "power-deny", "err-disable")]
    return {
        "total_ports": len(ports),
        "powered_ports": len(powered),
        "problem_ports": [p["interface"] for p in problems],
        "total_watts": round(sum(p["power"] for p in ports), 1),
        "devices": sorted({p["device"] for p in powered}),
    }


def save_output(ip: str, command: str, output: str, output_dir: str = "outputs") -> str:
    """Save command output to outputs/<ip>_<command>.txt and return the file path."""
    os.makedirs(output_dir, exist_ok=True)
    filename = os.path.join(output_dir, f"{ip}_{_sanitize_cmd_name(command)}.txt")
    with open(filename, "w", encoding="utf-8") as fh:
        fh.write(f"# Host: {ip}\n# Command: {command}\n# Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        fh.write(output)
    return filename



def powered_ports(ports: List[dict]) -> List[dict]:
    """Return only the ports that are supplying power (Oper = on), i.e. something is plugged in and drawing PoE."""
    return [p for p in ports if p["oper"].lower() == "on"]