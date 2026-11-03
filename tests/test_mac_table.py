"""Tests for the Show MAC Address Table feature. These run without a switch.

SAMPLE_OUTPUT is real "show mac address-table" output from our Project-LabSwitch.
"""
from cisco_automator.mac_table import parse_mac_table, group_by_port, summarize_mac_table

SAMPLE_OUTPUT = """
          Mac Address Table
-------------------------------------------

Vlan    Mac Address       Type        Ports
----    -----------       --------    -----
 100    009a.d266.d551    STATIC      Vl100
 100    3814.2892.54c4    DYNAMIC     Te1/0/48
 100    4014.82dd.899b    DYNAMIC     Te1/0/48
 100    98a2.c053.2fd1    DYNAMIC     Te1/0/48
 100    a4bb.6d9c.9546    DYNAMIC     Te1/0/48
 100    e454.e879.07f2    DYNAMIC     Te1/0/48
 600    009a.d266.d556    STATIC      Vl600
 600    4014.82dd.899b    DYNAMIC     Te1/0/48
 600    98a2.c053.2fd6    DYNAMIC     Te1/0/48
 600    a44c.c84f.b346    DYNAMIC     Te1/0/48
  20    687d.b492.4c4c    DYNAMIC     Gi1/0/1
  30    687d.b490.159c    DYNAMIC     Gi1/0/2
  10    009a.d266.d546    STATIC      Vl10
  10    a4b4.3973.09da    DYNAMIC     Gi1/0/3
"""


def test_skips_switch_own_entries():
    # The real output has 14 MACs, but 3 are the switch's own Vl SVIs. We should only get the 11 real devices.
    entries = parse_mac_table(SAMPLE_OUTPUT)
    assert len(entries) == 11
    assert all(e["port"] != "CPU" and not e["port"].startswith("Vl") for e in entries)


def test_reads_ap_on_project_switch():
    # Our AP is plugged into Gi1/0/1 on VLAN 20. Make sure we read every part of that line correctly.
    entries = parse_mac_table(SAMPLE_OUTPUT)
    ap = [e for e in entries if e["port"] == "Gi1/0/1"]
    assert ap == [{"vlan": "20", "mac": "687d.b492.4c4c", "type": "DYNAMIC", "port": "Gi1/0/1"}]


def test_skips_cpu_entries():
    # CPU lines are the switch talking to itself, not a device. They should be ignored.
    assert parse_mac_table(" All    0100.0ccc.cccc    STATIC      CPU") == []


def test_mac_is_lowercase():
    # Some outputs show MACs in uppercase. We always save them in lowercase.
    entries = parse_mac_table(" 20    687D.B492.4C4C    DYNAMIC     Gi1/0/1")
    assert entries[0]["mac"] == "687d.b492.4c4c"


def test_groups_ports_in_natural_order():
    # Ports should come out in the same order you'd see on the switch, with the uplink last.
    groups = group_by_port(parse_mac_table(SAMPLE_OUTPUT))
    assert list(groups) == ["Gi1/0/1", "Gi1/0/2", "Gi1/0/3", "Te1/0/48"]


def test_natural_order_puts_port_2_before_port_10():
    # Normal text sorting would put Gi1/0/10 before Gi1/0/2. Our sorting should not.
    output = " 20    687d.b492.4c4c    DYNAMIC     Gi1/0/10\n 30    687d.b490.159c    DYNAMIC     Gi1/0/2"
    assert list(group_by_port(parse_mac_table(output))) == ["Gi1/0/2", "Gi1/0/10"]


def test_summary():
    # Check the totals: 11 devices, the count per VLAN, and that the uplink Te1/0/48 has 8 MACs.
    summary = summarize_mac_table(parse_mac_table(SAMPLE_OUTPUT))
    assert summary["total_macs"] == 11
    assert summary["per_vlan"] == {"10": 1, "20": 1, "30": 1, "100": 5, "600": 3}
    assert summary["multi_mac_ports"] == {"Te1/0/48": 8}


def test_error_text_gives_no_entries():
    # If the switch can't be reached, the error message should not be read as MAC entries.
    assert parse_mac_table("ERROR connecting to 192.0.2.1: TCP connection to device failed.") == []