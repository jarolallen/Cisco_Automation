"""
run_gui.py

Small launcher script that prompts the user for credentials using getpass
and starts the Tkinter-based Cisco Automator GUI. Keep in mind that entering
passwords on the CLI will place them in the process memory for the duration
of the run; the program does not persist credentials to disk.

This file intentionally keeps the launcher minimal: it collects username,
password, and an optional enable secret and then constructs the GUI object.
"""

import getpass

from cisco_automator.gui_app import CiscoGUI


def main():
    # Print a short header so users executing the script directly know what
    # they're launching.
    print("Cisco Automator")

    # CLI credential prompts. Use getpass.getpass for passwords so they are
    # not echoed to the terminal. These credentials are passed into the GUI
    # object and used for subsequent SSH sessions; they are not stored on
    # disk by this launcher.
    username = input("Username: ")
    password = getpass.getpass("Password: ")
    enable_secret = getpass.getpass("Enable secret (press Enter to skip): ")

    # Instantiate and run the GUI. The GUI takes responsibility for network
    # operations and threading so this launcher simply enters the Tk main
    # loop and remains idle until the window is closed.
    app = CiscoGUI(username=username, password=password, enable_secret=enable_secret)
    app.mainloop()


if __name__ == "__main__":
    main()
