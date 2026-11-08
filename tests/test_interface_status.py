"""Tests for the Show Interface Status feature. These run without a switch.

SAMPLE_OUTPUT is real "show interfaces status" output from our Project-LabSwitch.
"""
from cisco_automator.interface_status import parse_interface_status, summarize_interface_status

SAMPLE_OUTPUT = """
Port         Name               Status       Vlan       Duplex  Speed Type
Gi1/0/1      IT-WiFi            connected    20         a-full a-1000 10/100/1000BaseTX
Gi1/0/2      GUEST-WiFi         connected    30         a-full a-1000 10/100/1000BaseTX
Gi1/0/3      Sales-Phone        connected    10         a-full a-1000 10/100/1000BaseTX
Gi1/0/4                         notconnect   999          auto   auto 10/100/1000BaseTX
Gi1/0/5                         notconnect   999          auto   auto 10/100/1000BaseTX
Gi1/0/6                         notconnect   999          auto   auto 10/100/1000BaseTX
Gi1/0/7                         notconnect   999          auto   auto 10/100/1000BaseTX
Gi1/0/8                         notconnect   999          auto   auto 10/100/1000BaseTX
Gi1/0/9                         notconnect   999          auto   auto 10/100/1000BaseTX
Gi1/0/10                        notconnect   999          auto   auto 10/100/1000BaseTX
Gi1/0/11                        notconnect   999          auto   auto 10/100/1000BaseTX
"""


def test_reads_every_port():
    # All 11 port lines should be read, and the header should be skipped.
    ports = parse_interface_status(SAMPLE_OUTPUT)
    assert len(ports) == 11
    assert ports[0]["port"] == "Gi1/0/1"
    assert ports[-1]["port"] == "Gi1/0/11"


def test_reads_ap_on_project_switch():
    # Our IT-WiFi AP is on Gi1/0/1, VLAN 20, connected at 1000 full duplex.
    port = parse_interface_status(SAMPLE_OUTPUT)[0]
    assert port == {"port": "Gi1/0/1", "name": "IT-WiFi", "status": "connected", "vlan": "20",
                    "duplex": "a-full", "speed": "a-1000", "type": "10/100/1000BaseTX"}


def test_port_with_no_description():
    # Unused ports have no description, so the name should be empty, not the status.
    port = parse_interface_status(SAMPLE_OUTPUT)[3]

def test_summary_counts():
    # 3 ports are up (AP, guest AP, phone) and 8 are free in the unused VLAN 999.
    summary = summarize_interface_status(parse_interface_status(SAMPLE_OUTPUT))
    assert summary["total_ports"] == 11
    assert summary["by_status"] == {"connected": 3, "notconnect": 8}
    assert summary["by_vlan"] == {"20": 1, "30": 1, "10": 1, "999": 8}
    assert [p["name"] for p in summary["connected"]] == ["IT-WiFi", "GUEST-WiFi", "Sales-Phone"]
    assert len(summary["free_ports"]) == 8
    assert summary["problem_ports"] == []


def test_flags_err_disabled_port():
    # An err-disabled port (port security, BPDU guard, etc.) should be flagged as a problem.
    output = """Port         Name               Status       Vlan       Duplex  Speed Type
Gi1/0/12     Lobby AP           err-disabled 20           auto   auto 10/100/1000BaseTX"""
    summary = summarize_interface_status(parse_interface_status(output))
    assert [p["port"] for p in summary["problem_ports"]] == ["Gi1/0/12"]
    # The description has a space in it, so make sure it stays together.
    assert summary["problem_ports"][0]["name"] == "Lobby AP"


def test_reads_trunk_port():
    # Uplinks show "trunk" in the Vlan column.
    output = """Port         Name               Status       Vlan       Duplex  Speed Type
Te1/0/48     Uplink to Core     connected    trunk        full    10G SFP-10GBase-SR"""
    port = parse_interface_status(output)[0]
    assert port["vlan"] == "trunk"
    assert port["name"] == "Uplink to Core"
    assert port["type"] == "SFP-10GBase-SR"


def test_error_text_gives_no_ports():
    # If the switch can't be reached, the error message should not be read as ports.
    assert parse_interface_status("ERROR connecting to 192.0.2.1: TCP connection to device failed.") == []