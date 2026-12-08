"""
Utilities to perform administrative actions on interfaces (shutdown / no shutdown).

This module contains a small helper that performs a terse configuration
change on a single interface. It is intentionally minimal: it connects with
the provided credentials, enters enable mode if a secret was supplied, and
runs a short config set consisting of 'interface <name>' and either
'shutdown' or 'no shutdown'. The raw output from the device is returned so
the caller/UI can display it to the user.

Note: Using this helper will change device configuration. Use caution and
ensure you have appropriate permissions and backups before applying bulk
changes.
"""

import time
from typing import Optional

try:
    from netmiko import ConnectHandler
except Exception:
    # Keep import optional for static environments where netmiko is not
    # installed. Callers expect an error string in that case.
    ConnectHandler = None

from . import core


def set_interface_state(device_ip: str, username: str, password: str, interface: str, action: str = 'shutdown', device_type: str = 'cisco_ios', secret: Optional[str] = None) -> str:
    """
    Set the administrative state of a single interface on a device.

    Parameters:
    - device_ip: IP or hostname of the target device
    - username/password: login credentials
    - interface: string name of the interface (e.g. "GigabitEthernet1/0/1")
    - action: 'shutdown' or 'no shutdown' (defaults to 'shutdown'). The
      'no shutdown' action first shuts down the interface, waits 15 seconds,
      then enables it again.
    - device_type: netmiko device_type
    - secret: optional enable secret to elevate privileges

    Returns the raw output from the config operation, or an error string
    beginning with 'ERROR' if the operation failed or netmiko is missing.
    """
    if ConnectHandler is None:
        return 'ERROR: netmiko not installed'

    # Build the device connection dictionary for netmiko
    device = {
        'device_type': device_type,
        'host': device_ip,
        'username': username,
        'password': password,
    }
    if secret:
        device['secret'] = secret

    try:
        conn = ConnectHandler(**device)

        # Try to enter enable mode if a secret was provided. Failure to
        # enter enable should not necessarily abort the whole operation; it
        # will be logged by netmiko if needed.
        if secret:
            try:
                conn.enable()
            except Exception:
                # continue even if enable fails
                pass

        # Prepare a short configuration sequence and send it with
        # send_config_set so the device enters config mode automatically.
        if action == 'shutdown':
            output = conn.send_config_set([f"interface {interface}", 'shutdown'])
        else:
            shutdown_output = conn.send_config_set([f"interface {interface}", 'shutdown'])
            time.sleep(15)
            enable_output = conn.send_config_set([f"interface {interface}", 'no shutdown'])
            output = f"{shutdown_output}\n{enable_output}"

        conn.disconnect()
        return output
    except Exception as exc:
        # Return an error string rather than raising so UI code can display
        # it directly and continue processing other interfaces.
        return core.connection_error_message(device_ip, exc)
