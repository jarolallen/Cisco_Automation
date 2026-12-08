"""
Cable Diagnostics feature.

Runs Cisco's TDR (Time Domain Reflectometry) cable test on one interface and
reads the result, so we can troubleshoot cable problems (broken wires, shorts,
bad terminations) without walking to the closet with a cable tester.
"""
import re
import time
from typing import List, Optional

from . import core

try:
    from netmiko import ConnectHandler
except Exception:  # keep import error friendly for users without netmiko installed
    ConnectHandler = None

# Only allow real interface names like Gi1/0/1, GigabitEthernet1/0/1, gigabitEthernet 1/0/1 or Te1/0/48.
# This stops anyone from typing something like "Gi1/0/1 ; reload" into the box.
_INTERFACE_NAME = re.compile(r"^(Gi|GigabitEthernet|Te|TenGigabitEthernet|Tw|TwoGigabitEthernet|Fa|FastEthernet|Mu|mGig) ?\d+(/\d+){1,2}$", re.IGNORECASE)

# Matches one pair line of "show cable-diagnostics tdr", for example:
# Gi1/0/1   1000M Pair A     3    +/- 10 meters Pair A      Normal
#                 Pair B     N/A                Pair B      Open
_PAIR_LINE = re.compile(
    r"(?P<pair>Pair [A-D])\s+"
    r"(?P<length>N/A|\d+\s+\+/-\s+\d+\s+meters)\s+"
    r"(?P<remote>Pair [A-D]|N/A)\s+"
    r"(?P<status>.+?)\s*$"
)

# What each TDR status usually means for Network Engineers when troubleshooting.
STATUS_MEANING = {
    "normal": "Pair is good",
    "open": "Broken wire or not punched down (also shows if nothing is plugged in on the far end)",
    "short": "Wires are touching each other, re-terminate the cable",
    "impedance mis": "Bad or damaged cable, wrong cable type, or a bad patch cable",
    "crosstalk": "Signal is leaking between pairs, usually a bad termination",
    "not completed": "Test did not finish, run it again",
    "not supported": "This port does not support the cable test",
}

# Cisco puts a "%" at the start of an error message when it rejects a command, for example:
# "% Invalid input detected at '^' marker." or "% Incomplete command."
_CLI_ERROR_MARKERS = ("% Invalid", "% Incomplete", "% Ambiguous", "% Unknown", "% Error", "% Unrecognized")


def command_rejected(output: str) -> bool:
    """Return True if the switch rejected the command (the output contains a Cisco "% ..." error)."""
    return any(marker in output for marker in _CLI_ERROR_MARKERS)


def is_valid_interface(name: str) -> bool:
    """Return True if the text looks like a real switch interface name."""
    # Check the name before sending anything to the switch.
    return bool(_INTERFACE_NAME.match(name.strip()))


def tdr_finished(output: str) -> bool:
    """Return True when the TDR result is ready (every pair has a result, none say Not Completed)."""
    # If the command "show cable-diagnostics" was run too early, the pairs say "Not Completed" (or the test is still in progress).
    pairs = parse_tdr(output)
    if not pairs or "in progress" in output.lower():
        return False
    return all(not p["status"].lower().startswith("not completed") for p in pairs)


# Returned when the user clicks Abort, so the GUI knows the test was stopped on purpose.
ABORTED = "ABORTED"


def _wait(seconds: float, cancel=None) -> bool:
    """Wait for a number of seconds, but stop right away if Abort is clicked. Returns True if aborted."""
    if cancel is None:
        time.sleep(seconds)
        return False
    # cancel.wait() returns early as soon as the Abort button sets the event.
    return cancel.wait(timeout=seconds)


def run_cable_test(ip: str, username: str, password: str, interface: str,
                   secret: Optional[str] = None, first_wait: int = 15, check_every: int = 5,
                   max_wait: int = 60, device_type: str = "cisco_ios", cancel=None) -> str:
    """Start the TDR test on one interface, wait for it to finish, and return the result text.

    cancel is an optional threading.Event. If the user clicks Abort, the wait stops right away,
    the SSH session is closed, and ABORTED is returned instead of a result.
    """
    if ConnectHandler is None:
        return "ERROR: netmiko not installed"
    if not is_valid_interface(interface):
        return f"ERROR: '{interface}' is not a valid interface name (example: Gi1/0/1)"

    device = {"device_type": device_type, "host": ip, "username": username, "password": password}
    if secret:
        device["secret"] = secret

    try:
        conn = ConnectHandler(**device)
        # The test command needs privileged mode (Switch#), so go into enable if we have a secret.
        if secret:
            conn.enable()

        # If Abort was clicked while we were still connecting, stop before starting the test.
        if cancel is not None and cancel.is_set():
            conn.disconnect()
            return ABORTED

        # Start the test. Some switches ask us to confirm first, so answer the prompt if it shows up.
        started = conn.send_command_timing(f"test cable-diagnostics tdr interface {interface}")
        if "[confirm]" in started:
            started += conn.send_command_timing("\n")
        elif "yes/no" in started.lower() or "[yes]" in started.lower():
            started += conn.send_command_timing("yes")

        # If the switch rejected the test, stop here. Otherwise "show cable-diagnostics" could still
        # return an OLD result from a previous test, and we would report a good cable by mistake.
        if command_rejected(started):
            conn.disconnect()
            error_line = next((line.strip() for line in started.splitlines() if line.strip().startswith("%")), started.strip())
            return f"ERROR: switch rejected the cable test on {interface}: {error_line}"

        # On our switch the test takes about 15 to 30 seconds. Wait 15 seconds, then check
        # every 5 seconds until the result is ready, and give up after 60 seconds.
        # If the user clicks Abort during any wait, close the session and stop.
        if _wait(first_wait, cancel):
            conn.disconnect()
            return ABORTED
        waited = first_wait
        result = conn.send_command(f"show cable-diagnostics tdr interface {interface}")
        while not tdr_finished(result) and waited < max_wait:
            if _wait(check_every, cancel):
                conn.disconnect()
                return ABORTED
            waited += check_every
            result = conn.send_command(f"show cable-diagnostics tdr interface {interface}")
        conn.disconnect()
        return result
    except Exception as exc:
        return core.connection_error_message(ip, exc)


def parse_tdr(output: str) -> List[dict]:
    """Turn "show cable-diagnostics tdr" text into a list of pairs (pair, length, status)."""
    # Each cable has 4 pairs (A, B, C, D). Read every pair line and skip the headers.
    pairs = []
    for line in output.splitlines():
        match = _PAIR_LINE.search(line)
        if match:
            pair = match.groupdict()
            # Clean up the spacing so "3    +/- 10 meters" becomes "3 +/- 10 meters".
            pair["length"] = " ".join(pair["length"].split())
            pairs.append(pair)
    return pairs


def summarize_tdr(pairs: List[dict]) -> dict:
    """Decide if the cable looks good, and list the pairs that have a problem."""
    # Any pair that is not "Normal" is a problem we should look at.
    problems = [p for p in pairs if p["status"].lower() != "normal"]
    return {
        "pairs_tested": len(pairs),
        "cable_ok": len(pairs) > 0 and not problems,
        "problem_pairs": problems,
    }


def explain_status(status: str) -> str:
    """Give a plain-English meaning for a TDR status like Open or Short."""
    return STATUS_MEANING.get(status.lower(), "Unknown status, check the cable")