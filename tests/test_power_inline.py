"""Tests for the Show Power Inline feature. These run without a switch."""
from cisco_automator.core import parse_power_inline, summarize_power_inline, powered_ports

SAMPLE_OUTPUT = """
Module   Available     Used     Remaining
          (Watts)     (Watts)    (Watts)
------   ---------   --------   ---------
1           435.0       33.2       401.8
Interface Admin  Oper       Power   Device              Class Max
                            (Watts)
--------- ------ ---------- ------- ------------------- ----- ----
Gi1/0/1   auto   off        0.0     n/a                 n/a   30.0
Gi1/0/2   auto   on         15.4    AIR-AP2802I-B-K9    4     30.0
Gi1/0/3   auto   on         17.8    Ieee PD             4     30.0
Gi1/0/4   auto   faulty     0.0     n/a                 n/a   30.0
"""


def test_finds_every_port():
    ports = parse_power_inline(SAMPLE_OUTPUT)
    assert [p["interface"] for p in ports] == ["Gi1/0/1", "Gi1/0/2", "Gi1/0/3", "Gi1/0/4"]


def test_reads_port_details():
    port = parse_power_inline(SAMPLE_OUTPUT)[1]
    assert port["oper"] == "on"
    assert port["power"] == 15.4
    assert port["device"] == "AIR-AP2802I-B-K9"
    assert port["poe_class"] == "4"


def test_device_name_with_space():
    port = parse_power_inline(SAMPLE_OUTPUT)[2]
    assert port["device"] == "Ieee PD"


def test_summary():
    summary = summarize_power_inline(parse_power_inline(SAMPLE_OUTPUT))
    assert summary["total_ports"] == 4
    assert summary["powered_ports"] == 2
    assert summary["problem_ports"] == ["Gi1/0/4"]
    assert summary["total_watts"] == 33.2


def test_error_text_gives_no_ports():
    ports = parse_power_inline("ERROR connecting to 192.0.2.1: TCP connection to device failed.")
    assert ports == []



def test_powered_ports_lists_interface_and_device():
    ports = powered_ports(parse_power_inline(SAMPLE_OUTPUT))
    assert [(p["interface"], p["device"]) for p in ports] == [
        ("Gi1/0/2", "AIR-AP2802I-B-K9"),
        ("Gi1/0/3", "Ieee PD"),
    ]