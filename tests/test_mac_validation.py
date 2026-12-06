"""Tests for MAC address validation. These run without a switch.

Checks valid MAC address formats and rejects incomplete or malformed addresses.
"""

from cisco_automator.input_validation import is_valid_mac_address
from types import SimpleNamespace
from unittest.mock import patch
from cisco_automator.gui_app import CiscoGUI

def test_accepts_colon_separated_mac():
    # Valid colon-separated MAC addresses should be accepted
    assert is_valid_mac_address("AA:BB:CC:DD:EE:FF")
    assert is_valid_mac_address("00:11:22:33:44:55")


def test_accepts_cisco_mac_format():
    # Cisco dotted MAC addresses should be accepted
    assert is_valid_mac_address("aabb.ccdd.eeff")
    assert is_valid_mac_address("0011.2233.4455")


def test_accepts_other_mac_formats():
    # Valid hyphen-separated and plain MAC addresses should be accepted
    assert is_valid_mac_address("AA-BB-CC-DD-EE-FF")
    assert is_valid_mac_address("AABBCCDDEEFF")


def test_rejects_incomplete_mac():
    # Incomplete MAC addresses should be rejected
    assert not is_valid_mac_address("AA:BB:CC")
    assert not is_valid_mac_address("aabb.ccdd")
    assert not is_valid_mac_address("0011223344")


def test_rejects_invalid_mac_characters():
    # MAC addresses containing invalid characters should be rejected
    assert not is_valid_mac_address("GG:HH:II:JJ:KK:LL")
    assert not is_valid_mac_address("AA:BB:CC:DD:EE:ZZ")


def test_rejects_empty_mac():
    # Empty MAC addresses should not be accepted.
    assert not is_valid_mac_address("")
    assert not is_valid_mac_address("   ")


def test_gui_rejects_incomplete_mac():
    # Incomplete MAC addresses should display a warning before searching.
    gui = SimpleNamespace(
        _get_device_list=lambda: ["127.0.0.1"],
        _read_targets=lambda: ["AA:BB:CC"]
    )

    with patch("cisco_automator.gui_app.messagebox.showwarning") as warning:
        CiscoGUI._find_interfaces(gui)

    warning.assert_called_once()


def test_gui_rejects_incomplete_cisco_mac():
    # Incomplete Cisco MAC addresses should be rejected before searching.
    gui = SimpleNamespace(
        _get_device_list=lambda: ["127.0.0.1"],
        _read_targets=lambda: ["aabb.ccdd"]
    )

    with patch("cisco_automator.gui_app.messagebox.showwarning") as warning:
        CiscoGUI._find_interfaces(gui)

    warning.assert_called_once()
