Cisco Automator
===============

Small Python utility and GUI to automate common Cisco device tasks via SSH.

Features
 - Run show commands (show version, show ip interface brief, show inventory) across one or more devices and save outputs to files (outputs/)
 - Search all devices for interfaces connected to a given MAC or IP (single target or a file of targets)
 - Select found interfaces and apply administrative actions: shutdown or no shutdown

Quickstart
----------

1. Install Python 3.8+ and Git if needed.

2. Install runtime dependencies:

   python -m pip install -r requirements.txt

   Note: Tkinter is part of the Python standard library on most platforms. On some
   Linux distributions you may need to install a separate package (e.g., python3-tk).

3. Prepare a device list file (optional). Create a plain text file with one device
   IP or hostname per line. Blank lines and lines starting with '#' are ignored.

4. Optionally prepare a target list file containing MAC or IP addresses (one per line)
   to search for. You can also enter a single MAC/IP in the GUI.

5. Run the GUI launcher and enter credentials when prompted:

   python run_gui.py

   - Enter Username and Password when prompted.
   - Optionally enter an Enable secret (press Enter to skip).

Usage (GUI)
-----------

- Enter a single device IP or click "Choose IP list file..." to load multiple devices.
- To run read-only commands across devices, click one of the show buttons.
- To find the interface for a MAC or IP, enter the target or choose a target file and click "Find Interfaces".
- A results dialog will show found interfaces. Select one or more and click "Restart Selected" to restart each interface by shutting it down, waiting 15 seconds, then enabling it. The standalone shutdown action is not offered.

Output files
------------
- Command outputs are saved to the outputs/ directory in the project root. This folder is ignored by git by default.

Security note
-------------
- Credentials are kept in process memory for the running GUI session and are not written to disk. Use appropriate operational caution when applying configuration changes.

Extending
---------
- The project is structured with a small package (cisco_automator) so you can add features by adding modules and extending the GUI.

Troubleshooting
---------------
- If the MAC/IP search misses entries, paste a sample of the device's "show mac address-table" output to help adapt the parser.
- Ensure devices are reachable and accept SSH, and that credentials have sufficient privileges for the requested commands.

