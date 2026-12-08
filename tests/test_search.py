
"""Tests for MAC address searching. These run without a switch.

Checks MAC address normalization and interface matching.
"""

from unittest.mock import patch

from cisco_automator import search


SAMPLE_MAC_TABLE = """
          Mac Address Table
-------------------------------------------

Vlan    Mac Address       Type        Ports
----    -----------       --------    -----
  20    687d.b492.4c4c    DYNAMIC     Gi1/0/1
"""


def test_recognizes_dashed_mac():
    # Dashed MAC addresses should be recognized
    assert search._is_mac("68-7d-b4-92-4c-4c")


def test_normalizes_dashed_mac():
    # Dashed MAC addresses should be converted to Cisco format
    mac = search._normalize_mac("68-7d-b4-92-4c-4c")
    assert mac == "687d.b492.4c4c"


def test_matches_dashed_mac_in_table():
    # Dashed MAC addresses should match Cisco-format MAC table output
    interfaces = search._parse_mac_table(
        SAMPLE_MAC_TABLE, "68-7d-b4-92-4c-4c"
    )

    assert interfaces == ["Gi1/0/1"]


def test_finds_interface_with_dashed_mac():
    # Searching with a dashed MAC should find the correct interface
    with patch(
        "cisco_automator.search.core.run_command_on_device",
        return_value=SAMPLE_MAC_TABLE
    ) as mock_command:
        matches = search.find_interfaces(
            ["127.0.0.1"],
            "test",
            "test",
            ["68-7d-b4-92-4c-4c"]
        )

    assert len(matches) == 1
    assert matches[0]["interface"] == "Gi1/0/1"
    assert matches[0]["found_mac"] == "687d.b492.4c4c"
    assert matches[0]["via"] == "mac"
    assert mock_command.call_count == 1
