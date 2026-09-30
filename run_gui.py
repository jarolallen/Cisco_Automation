"""
Launcher script for the Cisco Automator GUI.

This script prompts the user for username and password using getpass, then
starts the Tkinter GUI which performs the device actions.
"""
import getpass

from cisco_automator.gui_app import CiscoGUI


def main():
    print("Cisco Automator")
    username = input("Username: ")
    password = getpass.getpass("Password: ")
    enable_secret = getpass.getpass("Enable secret (press Enter to skip): ")

    app = CiscoGUI(username=username, password=password, enable_secret=enable_secret)
    app.mainloop()


if __name__ == "__main__":
    main()
