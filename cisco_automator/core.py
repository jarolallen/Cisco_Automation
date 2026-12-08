"""
Core networking helpers.

This module centralizes the low-level interaction with network devices using
netmiko. It exposes small, testable helper functions:

- read_device_file(path) -> List[str]: read a newline-delimited file with
  device IPs (comments and empty lines ignored).
- run_command_on_device(...): connect to a single device, optionally enter
  enable mode, run a show command and return the output or an error string.
- run_commands_on_devices(...): run one or more commands across a list of
  devices and save each command's output to a timestamped file under
  output_dir. A progress_callback(message) may be supplied to receive live
  status updates for UI display.

Design notes:
- Keep netmiko import optional to allow static inspection of the package on
  systems without netmiko installed. In that case run_command_on_device will
  return an error string so the rest of the program can handle it.
"""
import os
import time
import logging
import re
from typing import List
from .input_validation import is_valid_device_address

try:
    from netmiko import ConnectHandler
    from netmiko.exceptions import NetmikoAuthenticationException, NetmikoTimeoutException
except Exception:  # keep import error friendly for users without netmiko installed
    ConnectHandler = None
    NetmikoAuthenticationException = ()
    NetmikoTimeoutException = ()

LOG = logging.getLogger(__name__)


def connection_error_message(ip: str, exc: Exception) -> str:
    if isinstance(exc, NetmikoTimeoutException):
        return "ERROR: Connection to device timed out."
    if isinstance(exc, NetmikoAuthenticationException):
        return "ERROR: Authentication to device failed."
    return f"ERROR connecting to {ip}: {exc}"


def read_device_file(path: str) -> List[str]:
    """Read a newline-delimited list of device addresses from a file.

    The file format is simple: one host per line. Lines that are empty or
    start with '#' are treated as comments and ignored. Returns a list of
    stripped strings.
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
    # Create a short, filesystem-safe name for a command so the output can
    # be written to a file. Replace spaces and slashes and truncate
    # reasonably to avoid excessively long filenames.
    return cmd.replace(" ", "_").replace("/", "_")[:60]


def run_command_on_device(ip: str, username: str, password: str, command: str, device_type: str = "cisco_ios", secret: str = None) -> str:
    """Connect to a single device and run a single command.

    Parameters:
    - ip, username, password: credentials for device login
    - command: the show or exec command to run (string)
    - device_type: netmiko device_type, default 'cisco_ios'
    - secret: optional enable/secret to enter privileged exec mode

    Returns output as a string on success. If netmiko is not available or
    connection/command fails, returns a string starting with 'ERROR' that
    describes the failure. This design keeps the caller simple and allows
    the UI to display errors inline.
    """
    # Reject invalid device addresses before opening an SSH connection.
    if not is_valid_device_address(ip):
        return f"ERROR: Invalid device address: {ip}"

    if ConnectHandler is None:
        return "ERROR: netmiko not installed"

    device = {
        "device_type": device_type,
        "host": ip,
        "username": username,
        "password": password,
    }
    if secret:
        # netmiko accepts 'secret' in the device dict for enable mode.
        # We also call conn.enable() after connecting so devices requiring
        # explicit enable will be placed into privileged exec mode.
        device["secret"] = secret

    try:
        conn = ConnectHandler(**device)

        # If an enable secret was supplied attempt to elevate privileges.
        # Failures here are logged but do not stop execution -- some
        # environments may allow the command without enable or may reject
        # enable for the provided account.
        try:
            if secret:
                conn.enable()
        except Exception:
            LOG.exception("Failed to enter enable mode on %s", ip)

        # Execute the command and return raw text output.
        output = conn.send_command(command)
        conn.disconnect()
        return output
    except Exception as exc:
        LOG.exception("Error connecting to %s", ip)
        return connection_error_message(ip, exc)


def run_commands_on_devices(ips: List[str], username: str, password: str, commands: List[str], output_dir: str = "outputs", progress_callback=None, enable_secret: str = None) -> None:
    """Run a list of commands on a set of devices and save outputs to files.

    - ips: list of IP address strings
    - commands: list of command strings
    - output_dir: directory to write outputs into (created if missing)
    - progress_callback: optional callable(message: str) invoked with progress messages
    """
    # Ensure output directory exists. Each device+command pair is written to a
    # separate file so users can review individual command runs later.
    os.makedirs(output_dir, exist_ok=True)

    for ip in ips:
        for cmd in commands:
            # Notify caller/UI of progress if requested.
            msg = f"{time.strftime('%Y-%m-%d %H:%M:%S')} - {ip} - running: {cmd}"
            if progress_callback:
                try:
                    progress_callback(msg)
                except Exception:
                    # Don't let a faulty progress callback interrupt execution
                    pass
            LOG.info(msg)

            # Run the command on the device; run_command_on_device returns a
            # string (either output or an error message beginning with 'ERROR').
            output = run_command_on_device(ip, username, password, cmd, secret=enable_secret)

            # Write the output to a file named by device and command.
            name = _sanitize_cmd_name(cmd)
            filename = os.path.join(output_dir, f"{ip}_{name}.txt")
            try:
                with open(filename, "w", encoding="utf-8") as fh:
                    fh.write(f"# Host: {ip}\n# Command: {cmd}\n# Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                    fh.write(output)
                if progress_callback:
                    progress_callback(f"Wrote {filename}")
                    progress_callback(output)
            except Exception as exc:
                # If writing fails, log and report via callback but continue
                LOG.exception("Failed writing output for %s %s", ip, cmd)
                if progress_callback:
                    progress_callback(f"ERROR writing {filename}: {exc}")


# ---------------------------------------------------------------------------
# Show Power Inline feature
# ---------------------------------------------------------------------------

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
    """Parse port rows from Cisco's "show power inline" output."""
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
    """Summarize powered ports, problem ports, and PoE consumption."""
    powered = [port for port in ports if port["oper"].lower() == "on"]
    problems = [port for port in ports if port["oper"].lower() in ("faulty", "power-deny", "err-disable")]
    return {
        "total_ports": len(ports),
        "powered_ports": len(powered),
        "problem_ports": [port["interface"] for port in problems],
        "total_watts": round(sum(port["power"] for port in ports), 1),
        "devices": sorted({port["device"] for port in powered}),
    }


def save_output(ip: str, command: str, output: str, output_dir: str = "outputs") -> str:
    """Save command output to a host- and command-specific text file."""
    os.makedirs(output_dir, exist_ok=True)
    filename = os.path.join(output_dir, f"{ip}_{_sanitize_cmd_name(command)}.txt")
    with open(filename, "w", encoding="utf-8") as fh:
        fh.write(f"# Host: {ip}\n# Command: {command}\n# Time: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        fh.write(output)
    return filename


def powered_ports(ports: List[dict]) -> List[dict]:
    """Return ports whose operational PoE state is on."""
    return [port for port in ports if port["oper"].lower() == "on"]
