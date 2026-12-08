# Cisco Automator

A Tkinter desktop application for running common Cisco switch tasks over SSH. Connections use Netmiko's `cisco_ios` device type.

## Features

- Run `show version`, `show ip interface brief`, `show inventory`, `show vlan brief`, and `show cdp neighbors` on one or more devices.
- Review PoE status and powered/problem ports with **Show Power Inline**.
- Review MAC-address-table entries and interface status summaries.
- Search devices for interfaces associated with one or more IPv4 or MAC address targets.
- Restart selected interfaces found by a search. The application shuts each interface down, waits 15 seconds, then enables it again.
- Run cable TDR diagnostics on an interface, review pair results, and abort a running test.
- Generate and save Cisco `interface range` commands by PoE status, VLAN, or CDP neighbor model. These commands are previews and are not executed.

## Requirements

- Python 3.8 or later
- Netmiko (installed from `requirements.txt`)
- Tkinter, which is included with most Python installations. On some Linux distributions, install it separately (for example, `python3-tk`).
- SSH access and suitable credentials/privileges on the target Cisco devices

## Quickstart

1. Install the dependencies:

   ```sh
   python -m pip install -r requirements.txt
   ```

2. Start the application:

   ```sh
   python run_gui.py
   ```

3. Enter the device username, password, and optional enable secret in the terminal prompts. The password and enable secret are hidden while typing; press Enter to skip the enable secret.

## Usage

1. In the GUI, enter a single device IPv4 address or hostname, or choose a device-list text file. The file accepts one address per line; blank lines and lines beginning with `#` are ignored.
2. For target searches, enter one or more comma-separated IPv4/MAC addresses, or choose a target-list file with one target per line. MAC addresses may use colon-separated, dash-separated, Cisco dotted, or 12-hex-digit notation.
3. Select a command or feature button. Search results can be multi-selected for **Restart Selected**. Cable diagnostics require an interface name such as `Gi1/0/1`; the **Abort** button is enabled while a test is running.
4. **Generate Interface Ranges** asks for a filter type and value, then displays and saves matching range commands without sending configuration changes to the devices.

## Output

Command output is written to host- and command-specific text files in the repository's `outputs/` directory. Generated interface-range previews are also saved there when matches are found. The directory is ignored by Git by default.

## Operational and security notes

- Credentials are held in application memory for the session and are not saved to disk by the launcher.
- Restarting an interface causes a service interruption. Verify the selected devices and ports, and ensure you have authorization before applying changes.
- TDR support and command output vary by device model and software version. Use the results as diagnostics and confirm device-specific behavior before running tests.
- The application validates device addresses and cable-test interface names, but it does not replace operational review of the target device and command.

## Tests

Run the test suite from the repository root with:

```sh
python -m pytest

