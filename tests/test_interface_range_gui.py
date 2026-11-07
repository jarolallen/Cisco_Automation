
"""Tests for the Interface Range GUI's filter selection. These run without a switch.

SAMPLE outputs represent Cisco read-only command responses.
"""
from cisco_automator.interface_range import build_interface_range_commands
from cisco_automator.interface_range_gui import select_interfaces


SAMPLE_POWER_OUTPUT = """Gi1/0/1 auto off 0.0 n/a n/a 30.0
Gi1/0/2 auto on 15.4 AIR-AP2802I-B-K9 4 30.0
Gi1/0/3 auto on 17.8 Ieee PD 4 30.0
"""

SAMPLE_STATUS_OUTPUT = """Port      Name               Status       Vlan       Duplex  Speed Type
Gi1/0/1   Lobby AP           connected    20         a-full  a-1000 10/100/1000BaseTX
Gi1/0/2   Conference Room AP connected    20         a-full  a-1000 10/100/1000BaseTX
Gi1/0/3   Desk Phone         connected    30         a-full  a-1000 10/100/1000BaseTX
"""

SAMPLE_CDP_OUTPUT = """Device ID: AP-LOBBY
Platform: cisco C9130AXI-B, Capabilities: Router Trans-Bridge
Interface: GigabitEthernet1/0/1, Port ID (outgoing port): GigabitEthernet0

Device ID: AP-CONFERENCE
Platform: cisco C9130AXI-B, Capabilities: Router Trans-Bridge
Interface: GigabitEthernet1/0/4, Port ID (outgoing port): GigabitEthernet0
"""


def test_gui_selects_poe_interfaces():
    # The PoE filter should find powered ports and generate a range command.
    ports = select_interfaces("PoE status", "on", SAMPLE_POWER_OUTPUT)
    assert ports == ["Gi1/0/2", "Gi1/0/3"]
    assert build_interface_range_commands(ports) == [
        "interface range Gi1/0/2 - 3"
    ]


def test_gui_selects_vlan_interfaces():
    # The VLAN filter should select ports from the correct access VLAN.
    ports = select_interfaces("VLAN", "20", SAMPLE_STATUS_OUTPUT)
    assert ports == ["Gi1/0/1", "Gi1/0/2"]
    assert build_interface_range_commands(ports) == [
        "interface range Gi1/0/1 - 2"
    ]


def test_gui_selects_ap_model_interfaces():
    # The AP model filter should match CDP platform data.
    ports = select_interfaces("AP model", "C9130AXI", SAMPLE_CDP_OUTPUT)
    assert ports == ["Gi1/0/1", "Gi1/0/4"]
    assert build_interface_range_commands(ports) == [
        "interface range Gi1/0/1, Gi1/0/4"
    ]
