
"""Tests for the Show VLANs feature. These run without a switch.

SAMPLE_OUTPUT represents "show vlan brief" output from a Cisco switch,
using example VLAN names and interfaces.
"""
from unittest.mock import patch

from cisco_automator import core


SAMPLE_OUTPUT = """
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
1    default                          active    Gi1/0/5, Gi1/0/6
10   STAFF                            active    Gi1/0/1
20   WIFI                             active    Gi1/0/2
30   GUEST                            active    Gi1/0/3
999  UNUSED                           active    Gi1/0/7, Gi1/0/8
"""


def test_runs_show_vlan_command(tmp_path):
    # Make sure the application sends the correct read-only command.
    with patch("cisco_automator.core.run_command_on_device", return_value=SAMPLE_OUTPUT) as mock_command:
        core.run_commands_on_devices(
            ips=["192.0.2.10"],
            username="testuser",
            password="testpassword",
            commands=["show vlan brief"],
            output_dir=str(tmp_path),
        )

    mock_command.assert_called_once_with(
        "192.0.2.10", "testuser", "testpassword",
        "show vlan brief", secret=None
    )


def test_saves_vlan_output(tmp_path):
    # The saved output should contain the VLAN information returned by the switch.
    with patch("cisco_automator.core.run_command_on_device", return_value=SAMPLE_OUTPUT):
        core.run_commands_on_devices(
            ips=["192.0.2.10"],
            username="testuser",
            password="testpassword",
            commands=["show vlan brief"],
            output_dir=str(tmp_path),
        )

    output_file = tmp_path / "192.0.2.10_show_vlan_brief.txt"

    assert output_file.exists()

    saved_output = output_file.read_text(encoding="utf-8")

    assert "# Command: show vlan brief" in saved_output
    assert "STAFF" in saved_output
    assert "WIFI" in saved_output
    assert "GUEST" in saved_output
    assert "999" in saved_output


def test_saves_connection_error(tmp_path):
    # Connection errors should be recorded instead of crashing the application.
    error = "ERROR connecting to 192.0.2.10: TCP connection to device failed."

    with patch("cisco_automator.core.run_command_on_device", return_value=error):
        core.run_commands_on_devices(
            ips=["192.0.2.10"],
            username="testuser",
            password="testpassword",
            commands=["show vlan brief"],
            output_dir=str(tmp_path),
        )

    output_file = tmp_path / "192.0.2.10_show_vlan_brief.txt"
    saved_output = output_file.read_text(encoding="utf-8")

    assert error in saved_output
