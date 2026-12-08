"""
Tkinter GUI for the Cisco Automator.

This module implements a lightweight Tk-based user interface that allows a
user to run common read-only commands (show version, show ip interface brief,
show inventory) across a set of Cisco devices and to perform targeted
interface operations discovered by searching for IP/MAC addresses.

Design principles:
- Keep the UI responsive: long-running network operations are executed in
  worker threads and results are marshalled back to the main thread using
  `after(0, ...)` callbacks.
- Keep credential handling out of persistent storage: the launcher prompts
  for username/password/enable secret and the GUI merely holds these in
  memory for the session.
- Expose progress messages to the user via a scrolled text widget; also
  write command outputs to individual files under the outputs/ directory.
"""
import threading
import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox
from typing import List

from . import core
from . import search
from . import interface_actions
from . import mac_table
from . import interface_range_gui
from . import interface_status
from . import cable_diagnostics
from .input_validation import is_valid_device_address, is_valid_mac_address

class CiscoGUI(tk.Tk):
    def __init__(self, username: str, password: str, enable_secret: str = ""):
        super().__init__()
        self.title("Cisco Automator")
        self.geometry("700x500")

        self.username = username
        self.password = password
        self.enable_secret = enable_secret

        self.device_file = None
        self.target_file = None
        self.search_results = []

        # True while a task is running, so extra clicks don't start the same task again.
        self._busy = False
        # Set when the user clicks Abort, so a running cable test can stop early.
        self._cancel = threading.Event()

        # Construct UI elements
        self._build()

    def _build(self):
        # Top-level input frame contains device list selection and enable
        # secret entry as well as target inputs for the interface search.
        frame = tk.Frame(self)
        frame.pack(fill=tk.X, padx=6, pady=6)

        tk.Label(frame, text="Single IP:").grid(row=0, column=0, sticky=tk.W)
        self.single_ip = tk.Entry(frame)
        self.single_ip.grid(row=0, column=1, sticky=tk.EW)

        tk.Label(frame, text="Enable secret (optional):").grid(row=1, column=0, sticky=tk.W)
        self.enable_entry = tk.Entry(frame, show="*")
        self.enable_entry.grid(row=1, column=1, sticky=tk.EW)
        if self.enable_secret:
            self.enable_entry.insert(0, self.enable_secret)

        # Button to choose a text file containing device IPs (one per line).
        btn_file = tk.Button(frame, text="Choose IP list file...", command=self._choose_file)
        btn_file.grid(row=0, column=2, padx=4)

        self.lbl_file = tk.Label(frame, text="No file selected")
        self.lbl_file.grid(row=2, column=0, columnspan=3, sticky=tk.W)

        # Target selection (IP or MAC)
        tk.Label(frame, text="Target IP/MAC:").grid(row=3, column=0, sticky=tk.W)
        self.target_entry = tk.Entry(frame)
        self.target_entry.grid(row=3, column=1, sticky=tk.EW)

        # Button to choose a file containing targets (IP or MAC addresses).
        btn_target_file = tk.Button(frame, text="Choose target file...", command=self._choose_target_file)
        btn_target_file.grid(row=3, column=2, padx=4)

        self.lbl_target_file = tk.Label(frame, text="No target file selected")
        self.lbl_target_file.grid(row=4, column=0, columnspan=3, sticky=tk.W)

        btn_frame = tk.Frame(self)
        btn_frame.pack(fill=tk.X, padx=6, pady=6)

        # Read-only show commands that will be executed on the selected
        # devices and whose outputs are saved to outputs/ files.
        btn_show_ver = tk.Button(btn_frame, text="Show Version", command=lambda: self._run_command("show version"))
        btn_show_ver.pack(side=tk.LEFT, padx=4)

        btn_show_ip = tk.Button(btn_frame, text="Show IP Interface Brief", command=lambda: self._run_command("show ip interface brief"))
        btn_show_ip.pack(side=tk.LEFT, padx=4)

        btn_inv = tk.Button(btn_frame, text="Show Inventory", command=lambda: self._run_command("show inventory"))
        btn_inv.pack(side=tk.LEFT, padx=4)

        # Initiate a cross-device search for the target IP/MAC addresses.
        # Results are displayed in the listbox below for user selection.
        btn_find = tk.Button(btn_frame, text="Find Interfaces", command=self._find_interfaces)
        btn_find.pack(side=tk.LEFT, padx=4)

        btn_poe = tk.Button(btn_frame, text="Show Power Inline", command=self._run_power_inline)
        btn_poe.pack(side=tk.LEFT, padx=4)
        btn_mac = tk.Button(btn_frame, text="Show MAC Table", command=self._run_mac_table)
        btn_mac.pack(side=tk.LEFT, padx=4)

        # Interface Range Filtering
        range_frame = tk.Frame(self)
        range_frame.pack(fill=tk.X, padx=6, pady=2)

        btn_range = tk.Button(
            range_frame,
            text="Generate Interface Ranges",
            command=lambda: interface_range_gui.open_interface_range_dialog(self)
        )
        btn_range.pack(side=tk.LEFT, padx=4)
        # Show VLANs feature
        vlan_frame = tk.Frame(self)
        vlan_frame.pack(fill=tk.X, padx=6, pady=2)

        btn_vlan = tk.Button(
            vlan_frame,
            text="Show VLANs",
            command=lambda: self._run_command("show vlan brief")
        )
        btn_vlan.pack(side=tk.LEFT, padx=4)
        # Show CDP Neighbors
        cdp_frame = tk.Frame(self)
        cdp_frame.pack(fill=tk.X, padx=6, pady=2)

        btn_cdp = tk.Button(
            cdp_frame,
            text="Show CDP Neighbors",
            command=lambda: self._run_command("show cdp neighbors")
        )
        btn_cdp.pack(side=tk.LEFT, padx=4)
        btn_int_status = tk.Button(cdp_frame, text="Show Interface Status", command=self._run_interface_status)
        btn_int_status.pack(side=tk.LEFT, padx=4)

        # Cable Diagnostics: type an interface and run a TDR cable test on it
        cable_frame = tk.Frame(self)
        cable_frame.pack(fill=tk.X, padx=6, pady=2)
        tk.Label(cable_frame, text="Interface:").pack(side=tk.LEFT, padx=4)
        self.cable_entry = tk.Entry(cable_frame, width=15)
        self.cable_entry.pack(side=tk.LEFT, padx=4)
        btn_cable = tk.Button(cable_frame, text="Cable Diagnostics", command=self._run_cable_diag)
        btn_cable.pack(side=tk.LEFT, padx=4)
        # Abort stops a running cable test. It's greyed out until a test starts.
        self.btn_abort = tk.Button(cable_frame, text="Abort", state=tk.DISABLED, command=self._abort_task)
        self.btn_abort.pack(side=tk.LEFT, padx=4)

        self.progress = scrolledtext.ScrolledText(self, height=20)
        self.progress.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        # Results listbox: displays "device - interface (target)" strings and
        # allows multiple selection for bulk interface operations.
        res_frame = tk.Frame(self)
        res_frame.pack(fill=tk.BOTH, expand=False, padx=6, pady=6)
        tk.Label(res_frame, text="Found Interfaces (select multiple):").pack(anchor=tk.W)
        self.results_listbox = tk.Listbox(res_frame, selectmode=tk.MULTIPLE, height=6)
        self.results_listbox.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)
        self.results_scroll = tk.Scrollbar(res_frame, orient=tk.VERTICAL, command=self.results_listbox.yview)
        self.results_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.results_listbox.config(yscrollcommand=self.results_scroll.set)

        # Action buttons that operate on the selected listbox entries. These
        # perform configuration changes (shutdown / no shutdown) and thus
        # require caution from the user.
        action_frame = tk.Frame(self)
        action_frame.pack(fill=tk.X, padx=6, pady=6)
        btn_restart = tk.Button(action_frame, text="Restart Selected", command=lambda: self._set_selected_interfaces('restart'))
        btn_restart.pack(side=tk.LEFT, padx=4)

    def _choose_file(self):
        fp = filedialog.askopenfilename(title="Select IP list file", filetypes=[("Text files", "*.txt"), ("All files", "*")])
        if fp:
            self.device_file = fp
            self.lbl_file.config(text=fp)

    def _choose_target_file(self):
        fp = filedialog.askopenfilename(title="Select target list file", filetypes=[("Text files", "*.txt"), ("All files", "*")])
        if fp:
            self.target_file = fp
            self.lbl_target_file.config(text=fp)

    def _get_device_list(self) -> List[str]:
        if self.device_file:
            try:
                ips = core.read_device_file(self.device_file)
            except Exception as exc:
                messagebox.showerror("Error", f"Failed to read device file: {exc}")
                return []
        else:
            ip = self.single_ip.get().strip()
            if ip:
                ips = [ip]
            else:
                messagebox.showwarning("No devices", "Please enter a single IP or choose an IP list file")
                return []

        # Reject invalid device addresses before attempting a connection.
        invalid_ips = [ip for ip in ips if not is_valid_device_address(ip)]

        if invalid_ips:
            messagebox.showwarning(
                "Invalid IP Address",
                f"Invalid device address(es): {', '.join(invalid_ips)}"
            )
            return []
        return ips

    def _append(self, text: str):
        self.progress.configure(state=tk.NORMAL)  # the box may be disabled while a command runs
        self.progress.insert(tk.END, text + "\n")
        self.progress.see(tk.END)

    def _set_buttons_state(self, state, widget=None):
        """Enable or disable every button and text box in the window, including those inside frames and dialogs.

        The Abort button is skipped, because it needs to stay clickable while a task runs.
        """
        # The buttons sit inside frames, so we walk through every widget, not just the top-level ones.
        widget = widget or self
        for child in widget.winfo_children():
            if child is getattr(self, "btn_abort", None):
                continue
            if isinstance(child, (tk.Button, tk.Entry, tk.Menubutton)):
                try:
                    child.configure(state=state)
                except tk.TclError:
                    pass
            self._set_buttons_state(state, child)

    def _start_task(self) -> bool:
        """Mark the app as busy and grey out the buttons. Returns False if a task is already running."""
        if self._busy:
            self._append("A task is already running. Please wait for it to finish.")
            return False
        self._busy = True
        self._set_buttons_state(tk.DISABLED)
        return True

    def _finish_task(self):
        """Mark the app as not busy and turn the buttons back on."""
        self._busy = False
        self._set_buttons_state(tk.NORMAL)
        # The Abort button is only clickable while a cable test is running.
        if getattr(self, "btn_abort", None) is not None:
            self.btn_abort.configure(state=tk.DISABLED)

    def _run_in_background(self, worker):
        """Run a task in a background thread, and always re-enable the buttons when it ends (even after an error)."""
        def run():
            try:
                worker()
            finally:
                self.after(0, self._finish_task)

        threading.Thread(target=run, daemon=True).start()

    def _abort_task(self):
        """Ask the running cable test to stop. It stops within about a second once it's connected."""
        if self._busy and not self._cancel.is_set():
            self._cancel.set()
            self.btn_abort.configure(state=tk.DISABLED)
            self._append("Aborting... the cable test will stop in a moment.")

    def _show_operation_result(self, success_message: str, errors: List[str]):
        if errors:
            messagebox.showerror("Error", "\n".join(dict.fromkeys(errors)))
        else:
            messagebox.showinfo("Done", success_message)

    def _run_command(self, command: str):
        ips = self._get_device_list()
        if not ips:
            return

        if not self._start_task():
            return

        errors = []

        def progress_cb(msg: str):
            # called from worker thread; marshal to main thread
            if msg.startswith("ERROR"):
                errors.append(msg.splitlines()[0])
            self.after(0, lambda: self._append(msg))

        def worker():
            enable_secret = self.enable_entry.get().strip() or None
            core.run_commands_on_devices(ips, self.username, self.password, [command], output_dir="outputs", progress_callback=progress_cb, enable_secret=enable_secret)
            self.after(0, lambda: self._show_operation_result(f"Completed command: {command}", errors))

        self._run_in_background(worker)

    def _run_power_inline(self):
        """Run show power inline on each device and display PoE port details."""
        ips = self._get_device_list()
        if not ips:
            return
        enable_secret = self.enable_entry.get().strip() or None

        if not self._start_task():
            return

        def log(msg: str):
            self.after(0, lambda: self._append(msg))

        def worker():
            errors = []
            for ip in ips:
                log(f"{ip} - running: show power inline")
                output = core.run_command_on_device(ip, self.username, self.password, "show power inline", secret=enable_secret)
                filename = core.save_output(ip, "show power inline", output)
                log(f"Wrote {filename}")

                if output.startswith("ERROR"):
                    error = output.splitlines()[0]
                    errors.append(error)
                    log(error)
                    continue

                log(output)
                ports = core.parse_power_inline(output)
                powered = core.powered_ports(ports)
                log(f"--- Ports with PoE devices on {ip}: {len(powered)} ---")
                for port in powered:
                    log(f"{port['interface']:<12}{port['device']:<22}{port['power']} W")
                problems = core.summarize_power_inline(ports)["problem_ports"]
                if problems:
                    log(f"Problem ports: {', '.join(problems)}")
                log("")
            self.after(0, lambda: self._show_operation_result("Completed: show power inline", errors))

        self._run_in_background(worker)

    def _set_selected_interfaces(self, action: str):
        # action is 'shutdown' or 'no shutdown'
        sel = list(self.results_listbox.curselection())
        if not sel:
            messagebox.showwarning("No selection", "Please select one or more interfaces in the results list.")
            return

        if not self._start_task():
            return

        def progress_cb(msg: str):
            self.after(0, lambda: self._append(msg))

        def worker():
            errors = []
            for idx in sel:
                entry = self.search_results[idx]
                dev = entry['device']
                iface = entry['interface']
                progress_cb(f"{action} on {dev} {iface}")
                out = interface_actions.set_interface_state(dev, self.username, self.password, iface, action='no shutdown', secret=self.enable_entry.get().strip() or None)
                progress_cb(out)
                if out.startswith("ERROR"):
                    errors.append(out.splitlines()[0])
            self.after(0, lambda: self._show_operation_result(f"Action '{action}' applied to selected interfaces.", errors))

        self._run_in_background(worker)

    def _read_targets(self) -> List[str]:
        if self.target_file:
            try:
                return core.read_device_file(self.target_file)
            except Exception as exc:
                messagebox.showerror("Error", f"Failed to read target file: {exc}")
                return []
        t = self.target_entry.get().strip()
        if t:
            # allow comma-separated
            parts = [p.strip() for p in t.split(',') if p.strip()]
            return parts
        messagebox.showwarning("No targets", "Please enter a single target IP/MAC or choose a target list file")
        return []

    def _find_interfaces(self):
        ips = self._get_device_list()
        if not ips:
            return
        targets = self._read_targets()
        if not targets:
            return

        # Reject incomplete MAC addresses before starting a search
        for target in targets:
            mac_format = (
                ":" in target
                or (target.count(".") in (1, 2)
                    and all(c in "0123456789abcdefABCDEF." for c in target))
                or (target.count("-") >= 2
                    and all(c in "0123456789abcdefABCDEF-" for c in target))
            )

            if mac_format and not is_valid_mac_address(target):
                messagebox.showwarning(
                    "Invalid MAC Address",
                    f"Please enter a valid MAC address: {target}"
                )
                return

        if not self._start_task():
            return

        self.results_listbox.delete(0, tk.END)
        self.search_results = []

        def progress_cb(msg: str):
            self.after(0, lambda: self._append(msg))

        def worker():
            matches = search.find_interfaces(ips, self.username, self.password, targets, secret=self.enable_entry.get().strip() or None, progress_callback=progress_cb)
            # update listbox
            def update_ui():
                for m in matches:
                    label = f"{m['device']} - {m['interface']} (target: {m['target']})"
                    self.results_listbox.insert(tk.END, label)
                    self.search_results.append(m)
                if not matches:
                    messagebox.showinfo("No matches", "No interfaces found for the supplied targets.")
                else:
                    # Automatically present a dialog so the user can select
                    # found interfaces and apply actions. This makes the
                    # workflow clearer than expecting the user to find the
                    # small results list in the main window.
                    try:
                        self._open_results_dialog(matches)
                    except Exception:
                        pass
            self.after(0, update_ui)

        self._run_in_background(worker)

    def _open_results_dialog(self, matches):
        """Open a modal dialog listing matches with multi-select and action buttons.

        matches: list of match dicts as returned by search.find_interfaces
        """
        dlg = tk.Toplevel(self)
        dlg.title("Found Interfaces")
        dlg.geometry("600x300")
        dlg.transient(self)
        dlg.grab_set()

        tk.Label(dlg, text="Select one or more interfaces and choose an action:").pack(anchor=tk.W, padx=6, pady=6)

        lb = tk.Listbox(dlg, selectmode=tk.MULTIPLE)
        lb.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        for m in matches:
            label = f"{m['device']} - {m['interface']} (target: {m['target']})"
            lb.insert(tk.END, label)

        def do_action(action):
            sel = list(lb.curselection())
            if not sel:
                messagebox.showwarning("No selection", "Please select one or more interfaces to operate on.")
                return

            # Grey out the buttons (including this dialog's) while the restart runs.
            if not self._start_task():
                return

            def progress_cb(msg: str):
                self.after(0, lambda: self._append(msg))

            def worker_action():
                errors = []
                try:
                    for idx in sel:
                        entry = matches[idx]
                        dev = entry['device']
                        iface = entry['interface']
                        progress_cb(f"{action} on {dev} {iface}")
                        out = interface_actions.set_interface_state(dev, self.username, self.password, iface, action='no shutdown', secret=self.enable_entry.get().strip() or None)
                        progress_cb(out)
                        if out.startswith("ERROR"):
                            errors.append(out.splitlines()[0])
                    self.after(0, lambda: self._show_operation_result(f"Action '{action}' applied to selected interfaces.", errors))
                finally:
                    try:
                        dlg.grab_release()
                        dlg.destroy()
                    except Exception:
                        pass

            self._run_in_background(worker_action)

        btn_frame = tk.Frame(dlg)
        btn_frame.pack(fill=tk.X, padx=6, pady=6)
        tk.Button(btn_frame, text="Restart Selected", command=lambda: do_action('restart')).pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="Close", command=lambda: (dlg.grab_release(), dlg.destroy())).pack(side=tk.RIGHT, padx=4)

    def _set_selected_interfaces(self, action: str):
        # action is 'restart'
        sel = list(self.results_listbox.curselection())
        if not sel:
            messagebox.showwarning("No selection", "Please select one or more interfaces in the results list.")
            return

        if not self._start_task():
            return

        def progress_cb(msg: str):
            self.after(0, lambda: self._append(msg))

        def worker():
            errors = []
            for idx in sel:
                entry = self.search_results[idx]
                dev = entry['device']
                iface = entry['interface']
                progress_cb(f"{action} on {dev} {iface}")
                out = interface_actions.set_interface_state(dev, self.username, self.password, iface, action='no shutdown', secret=self.enable_entry.get().strip() or None)
                progress_cb(out)
                if out.startswith("ERROR"):
                    errors.append(out.splitlines()[0])
            self.after(0, lambda: self._show_operation_result(f"Action '{action}' applied to selected interfaces.", errors))

        self._run_in_background(worker)

    def _run_mac_table(self):
        """Run "show mac address-table" on each device, save it, and show the output organized by interface."""
        ips = self._get_device_list()
        if not ips:
            return
        enable_secret = self.enable_entry.get().strip() or None

        if not self._start_task():
            return

        def log(msg: str):
            self.after(0, lambda: self._append(msg))

        def worker():
            errors = []
            for ip in ips:
                log(f"{ip} - running: show mac address-table")
                output = core.run_command_on_device(ip, self.username, self.password, "show mac address-table", secret=enable_secret)
                filename = core.save_output(ip, "show mac address-table", output)
                log(f"Wrote {filename}")

                if output.startswith("ERROR"):
                    error = output.splitlines()[0]
                    errors.append(error)
                    log(error)
                    continue

                log(output)

                entries = mac_table.parse_mac_table(output)
                summary = mac_table.summarize_mac_table(entries)
                log(f"--- MAC summary for {ip} ---")
                log(f"Total MAC addresses: {summary['total_macs']}")
                vlans = "   ".join(f"VLAN {vlan}: {count}" for vlan, count in summary["per_vlan"].items())
                log(f"By VLAN:  {vlans or 'none'}")
                log("By interface:")
                log(f"{'Port':<12}{'VLAN':<7}{'MAC Address':<17}Type")
                for port, port_entries in mac_table.group_by_port(entries).items():
                    for i, entry in enumerate(port_entries):
                        name = port if i == 0 else ""
                        log(f"{name:<12}{entry['vlan']:<7}{entry['mac']:<17}{entry['type']}")
                if summary["multi_mac_ports"]:
                    multi = ", ".join(f"{port} ({count})" for port, count in summary["multi_mac_ports"].items())
                    log(f"Ports with more than 1 MAC: {multi}")
                log("")
            self.after(0, lambda: self._show_operation_result("Completed: show mac address-table", errors))

        self._run_in_background(worker)


    def _run_interface_status(self):
        """Run "show interfaces status" on each device, save it, and show a summary of the ports."""
        ips = self._get_device_list()
        if not ips:
            return
        enable_secret = self.enable_entry.get().strip() or None

        if not self._start_task():
            return

        def log(msg: str):
            self.after(0, lambda: self._append(msg))

        def worker():
            errors = []
            for ip in ips:
                log(f"{ip} - running: show interfaces status")
                output = core.run_command_on_device(ip, self.username, self.password, "show interfaces status", secret=enable_secret)
                filename = core.save_output(ip, "show interfaces status", output)
                log(f"Wrote {filename}")

                if output.startswith("ERROR"):
                    error = output.splitlines()[0]
                    errors.append(error)
                    log(error)
                    continue

                log(output)

                ports = interface_status.parse_interface_status(output)
                summary = interface_status.summarize_interface_status(ports)
                log(f"--- Interface summary for {ip} ---")
                log(f"Total ports: {summary['total_ports']}")
                statuses = "   ".join(f"{status}: {count}" for status, count in summary["by_status"].items())
                log(f"By status:  {statuses}")
                log(f"Connected ports ({len(summary['connected'])}):")
                log(f"{'Port':<12}{'Name':<20}{'VLAN':<8}{'Speed':<8}Duplex")
                for port in summary["connected"]:
                    log(f"{port['port']:<12}{port['name'] or '-':<20}{port['vlan']:<8}{port['speed']:<8}{port['duplex']}")
                if summary["problem_ports"]:
                    log("Problem ports:")
                    for port in summary["problem_ports"]:
                        log(f"  {port['port']} ({port['name'] or 'no description'}) is {port['status']}")
                else:
                    log("Problem ports: none")
                log(f"Free ports: {len(summary['free_ports'])}")
                log("")
            self.after(0, lambda: self._show_operation_result("Completed: show interfaces status", errors))

        self._run_in_background(worker)

    def _run_cable_diag(self):
        """Run a TDR cable test on one interface and show which pairs are good or bad."""
        ips = self._get_device_list()
        if not ips:
            return
        interface = self.cable_entry.get().strip()
        if not cable_diagnostics.is_valid_interface(interface):
            messagebox.showwarning("Interface", "Please enter a valid interface, for example Gi1/0/1")
            return
        enable_secret = self.enable_entry.get().strip() or None

        if not self._start_task():
            return
        # Turn on the Abort button for this test.
        self._cancel.clear()
        self.btn_abort.configure(state=tk.NORMAL)

        def log(msg: str):
            self.after(0, lambda: self._append(msg))

        def worker():
            errors = []
            for ip in ips:
                log(f"{ip} - running cable test on {interface} (takes about 15 to 30 seconds, click Abort to stop)...")
                output = cable_diagnostics.run_cable_test(ip, self.username, self.password, interface,
                                                          secret=enable_secret, cancel=self._cancel)
                if output == cable_diagnostics.ABORTED:
                    log(f"Cable test on {interface} ({ip}) was aborted.")
                    log("")
                    self.after(0, lambda: messagebox.showinfo("Aborted", f"Cable diagnostics on {interface} was aborted."))
                    return
                filename = core.save_output(ip, f"cable diagnostics {interface}", output)
                log(f"Wrote {filename}")

                if output.startswith("ERROR"):
                    error = output.splitlines()[0]
                    errors.append(error)
                    log(error)
                    continue

                log(output)

                pairs = cable_diagnostics.parse_tdr(output)
                summary = cable_diagnostics.summarize_tdr(pairs)
                log(f"--- Cable check for {interface} on {ip} ---")
                for pair in pairs:
                    log(f"{pair['pair']:<8}{pair['length']:<18}{pair['status']}")
                if summary["cable_ok"]:
                    log("Result: Cable looks good. All pairs are Normal.")
                elif not pairs:
                    log("Result: No pair results found. The port may not support the cable test.")
                else:
                    log("Result: Problem found.")
                    for pair in summary["problem_pairs"]:
                        log(f"  {pair['pair']} is {pair['status']}: {cable_diagnostics.explain_status(pair['status'])}")
                log("")
            self.after(0, lambda: self._show_operation_result(f"Completed: cable diagnostics on {interface}", errors))

        self._run_in_background(worker)
