
"""Tests for the Show CDP Neighbors feature. These run without a switch.

SAMPLE_OUTPUT is based on "show cdp neighbors" output from our Project-LabSwitch,
with example neighbor names.
"""
from unittest.mock import patch

from cisco_automator import core


SAMPLE_OUTPUT = """
Device ID          Local Intrfce     Holdtme    Capability   Platform    Port ID
AP-TEST            Gig 1/0/1        148        R T          C9130AXI-   Gig 0
Switch-TEST        Ten 1/0/48       156        S I          C9407R      Ten 1/0/44

Total cdp entries displayed : 2
"""


def test_runs_cdp_command(tmp_path):
    # Make sure the application sends the correct read-only command to the switch.
    with patch("cisco_automator.core.run_command_on_device", return_value=SAMPLE_OUTPUT) as mock_command:
        core.run_commands_on_devices(
            ips=["192.0.2.10"],
            username="testuser",
            password="testpassword",
            commands=["show cdp neighbors"],
            output_dir=str(tmp_path),
        )
    mock_command.assert_called_once_with(
        "192.0.2.10", "testuser", "testpassword", "show cdp neighbors", secret=None
    )


def test_saves_cdp_neighbors(tmp_path):
    # The output file should contain the command and the neighbors returned by the switch.
    with patch("cisco_automator.core.run_command_on_device", return_value=SAMPLE_OUTPUT):
        core.run_commands_on_devices(
            ips=["192.0.2.10"],
            username="testuser",
            password="testpassword",
            commands=["show cdp neighbors"],
            output_dir=str(tmp_path),
        )
    output_file = tmp_path / "192.0.2.10_show_cdp_neighbors.txt"
    assert output_file.exists()
    saved_output = output_file.read_text(encoding="utf-8")
    assert "# Command: show cdp neighbors" in saved_output
    assert "AP-TEST" in saved_output
    assert "Switch-TEST" in saved_output
    assert "Total cdp entries displayed : 2" in saved_output


def test_saves_connection_error(tmp_path):
    # If the switch cannot be reached, the output file should record the error.
    error = "ERROR connecting to 192.0.2.10: TCP connection to device failed."
    with patch("cisco_automator.core.run_command_on_device", return_value=error):
        core.run_commands_on_devices(
            ips=["192.0.2.10"],
            username="testuser",
            password="testpassword",
            commands=["show cdp neighbors"],
            output_dir=str(tmp_path),
        )
    saved_output = (tmp_path / "192.0.2.10_show_cdp_neighbors.txt").read_text(encoding="utf-8")
    assert error in saved_output
