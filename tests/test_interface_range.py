
"""Tests for the Interface Range Filtering feature. These run without a switch.

Checks interface grouping, sorting, duplicate removal, Cisco range limits,
PoE status filtering, VLAN filtering, and AP model filtering.
"""
import pytest

from cisco_automator.core import parse_power_inline
from cisco_automator.interface_range import (
    build_interface_range_commands,
    filter_interfaces_by_poe,
    parse_interface_status,
    filter_interfaces_by_vlan,
    parse_cdp_neighbors_detail,
    filter_interfaces_by_ap_model,
    validate_vlan_id
)


def test_groups_consecutive_interfaces():
    # Consecutive ports should be combined into a single range.
    interfaces = ["Gi1/0/1", "Gi1/0/2", "Gi1/0/3"]
    commands = build_interface_range_commands(interfaces)
    assert commands == ["interface range Gi1/0/1 - 3"]


def test_sorts_interfaces_and_removes_duplicates():
    # Ports should be sorted numerically, and repeated ports should only appear once.
    interfaces = ["Gi1/0/10", "Gi1/0/3", "Gi1/0/2", "Gi1/0/2"]
    commands = build_interface_range_commands(interfaces)
    assert commands == ["interface range Gi1/0/2 - 3, Gi1/0/10"]


def test_keeps_different_modules_separate():
    # Ports on different modules should not be combined into one range.
    interfaces = ["Gi1/0/1", "Gi2/0/1"]
    commands = build_interface_range_commands(interfaces)
    assert commands == ["interface range Gi1/0/1, Gi2/0/1"]


def test_splits_commands_when_range_limit_is_reached():
    # Split long selections into commands with no more than max_ranges segments.
    interfaces = [
        "Gi1/0/1", "Gi1/0/3", "Gi1/0/5",
        "Gi1/0/7", "Gi1/0/9", "Gi1/0/11",
    ]
    commands = build_interface_range_commands(interfaces, max_ranges=5)
    assert commands == [
        "interface range Gi1/0/1, Gi1/0/3, Gi1/0/5, Gi1/0/7, Gi1/0/9",
        "interface range Gi1/0/11",
    ]


def test_empty_interface_list():
    # No matching interfaces should produce no commands.
    assert build_interface_range_commands([]) == []


def test_invalid_interface():
    # Invalid interface names should be rejected.
    with pytest.raises(ValueError):
        build_interface_range_commands(["invalid-port"])


def test_invalid_range_limit():
    # The maximum number of ranges must be at least one.
    with pytest.raises(ValueError):
        build_interface_range_commands(["Gi1/0/1"], max_ranges=0)


def test_filters_powered_interfaces():
    # Only ports with active PoE should be returned.
    output = """
Gi1/0/1 auto off 0.0 n/a n/a 30.0
Gi1/0/2 auto on 15.4 AIR-AP2802I-B-K9 4 30.0
Gi1/0/3 auto on 17.8 Ieee PD 4 30.0
"""
    ports = parse_power_inline(output)
    assert filter_interfaces_by_poe(ports, "on") == ["Gi1/0/2", "Gi1/0/3"]


def test_filters_inactive_interfaces():
    # Only ports with PoE turned off should be returned.
    output = """
Gi1/0/1 auto off 0.0 n/a n/a 30.0
Gi1/0/2 auto on 15.4 AIR-AP2802I-B-K9 4 30.0
"""
    ports = parse_power_inline(output)
    assert filter_interfaces_by_poe(ports, "off") == ["Gi1/0/1"]


SAMPLE_STATUS_OUTPUT = """Port      Name               Status       Vlan       Duplex  Speed Type
Gi1/0/1   Lobby AP           connected    20         a-full  a-1000 10/100/1000BaseTX
Gi1/0/2   Conference Room AP connected    20         a-full  a-1000 10/100/1000BaseTX
Gi1/0/3   Desk Phone         connected    30         a-full  a-1000 10/100/1000BaseTX
Gi1/0/4                      notconnect   20           auto    auto 10/100/1000BaseTX
Te1/0/48  Uplink             connected    trunk      a-full a-10000 10GBase-SR
"""


def test_reads_vlan_from_interface_status():
    # Read the interface and configured access VLAN, even when names have spaces.
    ports = parse_interface_status(SAMPLE_STATUS_OUTPUT)
    assert ports[1] == {
        "interface": "Gi1/0/2",
        "status": "connected",
        "vlan": "20"
    }
    assert len(ports) == 5


def test_filters_by_vlan_without_trunks():
    # Only access ports assigned to VLAN 20 should match, not uplink trunks.
    ports = parse_interface_status(SAMPLE_STATUS_OUTPUT)
    assert filter_interfaces_by_vlan(ports, 20) == [
        "Gi1/0/1", "Gi1/0/2", "Gi1/0/4"
    ]

    commands = build_interface_range_commands(
        filter_interfaces_by_vlan(ports, 20)
    )
    assert commands == ["interface range Gi1/0/1 - 2, Gi1/0/4"]


def test_rejects_invalid_vlan():
    # VLAN IDs outside the normal range should not be accepted.
    with pytest.raises(ValueError):
        filter_interfaces_by_vlan([], "trunk")

    with pytest.raises(ValueError):
        filter_interfaces_by_vlan([], 4095)


def test_empty_or_error_interface_status():
    # An empty response or switch error should not produce usable interfaces.
    assert parse_interface_status("") == []
    assert parse_interface_status("ERROR connecting to switch") == []


SAMPLE_CDP_DETAIL = """-------------------------
Device ID: AP-LOBBY
Entry address(es):
  IP address: 192.0.2.11
Platform: cisco C9130AXI-B, Capabilities: Router Trans-Bridge
Interface: GigabitEthernet1/0/1, Port ID (outgoing port): GigabitEthernet0
Holdtime : 148 sec

-------------------------
Device ID: AP-CONFERENCE
Platform: cisco C9130AXI-B, Capabilities: Router Trans-Bridge
Interface: GigabitEthernet1/0/4, Port ID (outgoing port): GigabitEthernet0
Holdtime : 170 sec

-------------------------
Device ID: AP-OLD
Platform: cisco C9120AXI-B, Capabilities: Router Trans-Bridge
Interface: GigabitEthernet1/0/2, Port ID (outgoing port): GigabitEthernet0

-------------------------
Device ID: CORE-SWITCH
Platform: cisco C9407R, Capabilities: Switch IGMP
Interface: TenGigabitEthernet1/0/48, Port ID (outgoing port): TenGigabitEthernet1/0/44
"""


def test_reads_cdp_device_models_and_local_interfaces():
    # CDP detail exposes the full model and local switch interface.
    neighbors = parse_cdp_neighbors_detail(SAMPLE_CDP_DETAIL)

    assert len(neighbors) == 4
    assert neighbors[0] == {
        "device_id": "AP-LOBBY",
        "model": "C9130AXI-B",
        "interface": "Gi1/0/1"
    }
    assert neighbors[3]["interface"] == "Te1/0/48"


def test_filters_ap_model_and_builds_range():
    # Select only access points matching the requested model.
    neighbors = parse_cdp_neighbors_detail(SAMPLE_CDP_DETAIL)
    interfaces = filter_interfaces_by_ap_model(neighbors, "C9130AXI")

    assert interfaces == ["Gi1/0/1", "Gi1/0/4"]
    assert build_interface_range_commands(interfaces) == [
        "interface range Gi1/0/1, Gi1/0/4"
    ]


def test_ap_model_filter_is_case_insensitive():
    # Model searches should not require exact capitalization.
    neighbors = parse_cdp_neighbors_detail(SAMPLE_CDP_DETAIL)
    assert filter_interfaces_by_ap_model(neighbors, "c9120axi") == [
        "Gi1/0/2"
    ]


def test_rejects_empty_ap_model():
    # An empty model would accidentally match every neighbor.
    with pytest.raises(ValueError):
        filter_interfaces_by_ap_model([], " ")


def test_cdp_summary_or_error_not_mistaken_for_detail():
    # Only detailed CDP output has the fields this parser requires.
    assert parse_cdp_neighbors_detail(
        "Device ID Local Intrfce Holdtme Capability Platform Port ID"
    ) == []

    assert parse_cdp_neighbors_detail("ERROR connecting to switch") == []


def test_accepts_valid_vlan_ids():
    # VLAN IDs within the supported range should be accepted.
    assert validate_vlan_id("1") == 1
    assert validate_vlan_id("20") == 20
    assert validate_vlan_id("4094") == 4094


def test_rejects_nonnumeric_vlan_ids():
    # VLAN IDs containing letters or commands should be rejected.
    with pytest.raises(ValueError):
        validate_vlan_id("ABC123")
    with pytest.raises(ValueError):
        validate_vlan_id("20; reload")


def test_rejects_out_of_range_vlan_ids():
    # VLAN IDs outside the supported range should be rejected.
    with pytest.raises(ValueError):
        validate_vlan_id("0")
    with pytest.raises(ValueError):
        validate_vlan_id("5000")


def test_rejects_empty_vlan_ids():
    # Empty VLAN IDs should be rejected.
    with pytest.raises(ValueError):
        validate_vlan_id("")
