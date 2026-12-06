"""Tests for IP address validation. These run without a switch.

Checks valid IP addresses, invalid IP addresses, and hostname validation.
"""

from cisco_automator.input_validation import is_valid_device_address
from types import SimpleNamespace
from unittest.mock import patch
from cisco_automator import core
from cisco_automator.gui_app import CiscoGUI


def test_accepts_valid_ip_addresses():
    # Valid IPv4 addresses should be accepted
    assert is_valid_device_address("192.168.1.1")
    assert is_valid_device_address("10.0.0.1")
    assert is_valid_device_address("127.0.0.1")


def test_accepts_valid_hostnames():
    # Valid device hostnames should be accepted
    assert is_valid_device_address("switch01.example.com")
    assert is_valid_device_address("switch01")


def test_rejects_out_of_range_ip_addresses():
    # IP addresses with numbers greater than 255 should be rejected
    assert not is_valid_device_address("256.300.1.1")
    assert not is_valid_device_address("999.999.999.999")
    assert not is_valid_device_address("192.168.1.256")


def test_rejects_incomplete_ip_addresses():
    # IP addresses with missing sections should be rejected
    assert not is_valid_device_address("10.10.128")
    assert not is_valid_device_address("192.168.1")


def test_rejects_empty_address():
    # Empty addresses should not be accepted
    assert not is_valid_device_address("")
    assert not is_valid_device_address("   ")


def test_rejects_invalid_hostnames():
    # Hostnames containing spaces or invalid characters should be rejected
    assert not is_valid_device_address("not a valid host")
    assert not is_valid_device_address("switch_name!")


def test_rejects_malformed_numeric_addresses():
    # Malformed numeric addresses should be rejected
    assert not is_valid_device_address("192.168.1.")
    assert not is_valid_device_address("192..168.1")
    assert not is_valid_device_address("12345")


def test_invalid_ip_does_not_connect(monkeypatch):
    # Invalid IP addresses should not attempt an SSH connection.
    connections = []

    def fake_connect(**kwargs):
        connections.append(kwargs)

    monkeypatch.setattr(core, "ConnectHandler", fake_connect)

    result = core.run_command_on_device(
        "256.300.1.1", "test", "test", "show version"
    )

    assert result.startswith("ERROR")
    assert connections == []


def test_gui_rejects_invalid_single_ip():
    # Invalid single IP addresses should display a warning.
    gui = SimpleNamespace(
        device_file=None,
        single_ip=SimpleNamespace(get=lambda: "256.300.1.1")
    )

    with patch("cisco_automator.gui_app.messagebox.showwarning") as warning:
        devices = CiscoGUI._get_device_list(gui)

    assert devices == []
    warning.assert_called_once()


def test_gui_rejects_invalid_ip_file(tmp_path):
    # Device files containing invalid IP addresses should be rejected.
    device_file = tmp_path / "devices.txt"
    device_file.write_text(
        "192.168.1.1\n999.999.999.999\n",
        encoding="utf-8"
    )

    gui = SimpleNamespace(
        device_file=str(device_file),
        single_ip=SimpleNamespace(get=lambda: "")
    )

    with patch("cisco_automator.gui_app.messagebox.showwarning") as warning:
        devices = CiscoGUI._get_device_list(gui)

    assert devices == []
    warning.assert_called_once()
