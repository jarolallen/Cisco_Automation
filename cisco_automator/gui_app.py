"""
Tkinter GUI for the Cisco automator.

This GUI is launched from the run_gui.py script which prompts for username/password
using getpass and then instantiates CiscoGUI with those credentials.
"""
import threading
import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox
from typing import List

from . import core


class CiscoGUI(tk.Tk):
    def __init__(self, username: str, password: str, enable_secret: str = ""):
        super().__init__()
        self.title("Cisco Automator")
        self.geometry("700x500")

        self.username = username
        self.password = password
        self.enable_secret = enable_secret

        self.device_file = None

        self._build()

    def _build(self):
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

        btn_file = tk.Button(frame, text="Choose IP list file...", command=self._choose_file)
        btn_file.grid(row=0, column=2, padx=4)

        self.lbl_file = tk.Label(frame, text="No file selected")
        self.lbl_file.grid(row=2, column=0, columnspan=3, sticky=tk.W)

        btn_frame = tk.Frame(self)
        btn_frame.pack(fill=tk.X, padx=6, pady=6)

        btn_show_ver = tk.Button(btn_frame, text="Show Version", command=lambda: self._run_command("show version"))
        btn_show_ver.pack(side=tk.LEFT, padx=4)

        btn_show_ip = tk.Button(btn_frame, text="Show IP Interface Brief", command=lambda: self._run_command("show ip interface brief"))
        btn_show_ip.pack(side=tk.LEFT, padx=4)

        btn_inv = tk.Button(btn_frame, text="Show Inventory", command=lambda: self._run_command("show inventory"))
        btn_inv.pack(side=tk.LEFT, padx=4)

        btn_poe = tk.Button(btn_frame, text="Show Power Inline", command=self._run_power_inline)
        btn_poe.pack(side=tk.LEFT, padx=4)

        self.progress = scrolledtext.ScrolledText(self, height=20)
        self.progress.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

    def _choose_file(self):
        fp = filedialog.askopenfilename(title="Select IP list file", filetypes=[("Text files", "*.txt"), ("All files", "*")])
        if fp:
            self.device_file = fp
            self.lbl_file.config(text=fp)

    def _get_device_list(self) -> List[str]:
        if self.device_file:
            try:
                return core.read_device_file(self.device_file)
            except Exception as exc:
                messagebox.showerror("Error", f"Failed to read device file: {exc}")
                return []
        ip = self.single_ip.get().strip()
        if ip:
            return [ip]
        messagebox.showwarning("No devices", "Please enter a single IP or choose an IP list file")
        return []

    def _append(self, text: str):
        self.progress.configure(state=tk.NORMAL)  # the box may be disabled while a command runs
        self.progress.insert(tk.END, text + "\n")
        self.progress.see(tk.END)

    def _run_command(self, command: str):
        ips = self._get_device_list()
        if not ips:
            return

        # disable UI by making buttons insensitive - simple approach: disable window
        for child in self.winfo_children():
            try:
                child.configure(state=tk.DISABLED)
            except tk.TclError:
                # some widgets (Frame, Label) do not support 'state' option
                pass

        def progress_cb(msg: str):
            # called from worker thread; marshal to main thread
            self.after(0, lambda: self._append(msg))

        def worker():
            try:
                enable_secret = self.enable_entry.get().strip() or None
                core.run_commands_on_devices(ips, self.username, self.password, [command], output_dir="outputs", progress_callback=progress_cb, enable_secret=enable_secret)
                self.after(0, lambda: messagebox.showinfo("Done", f"Completed command: {command}"))
            finally:
                # re-enable UI
                def reenable():
                    for child in self.winfo_children():
                        try:
                            child.configure(state=tk.NORMAL)
                        except tk.TclError:
                            pass
                self.after(0, reenable)

        t = threading.Thread(target=worker, daemon=True)
        t.start()

    def _run_power_inline(self):
        """Run "show power inline" on each device, save it, and show the output plus the ports with PoE devices."""
        ips = self._get_device_list()
        if not ips:
            return
        enable_secret = self.enable_entry.get().strip() or None

        def log(msg: str):
            self.after(0, lambda: self._append(msg))

        def worker():
            for ip in ips:
                log(f"{ip} - running: show power inline")
                output = core.run_command_on_device(ip, self.username, self.password, "show power inline", secret=enable_secret)
                filename = core.save_output(ip, "show power inline", output)
                log(f"Wrote {filename}")

                if output.startswith("ERROR"):
                    log(output.splitlines()[0])
                    continue

                log(output)

                ports = core.parse_power_inline(output)
                powered = core.powered_ports(ports)
                log(f"--- Ports with PoE devices on {ip}: {len(powered)} ---")
                for p in powered:
                    log(f"{p['interface']:<12}{p['device']:<22}{p['power']} W")
                problems = core.summarize_power_inline(ports)["problem_ports"]
                if problems:
                    log(f"Problem ports: {', '.join(problems)}")
                log("")
            self.after(0, lambda: messagebox.showinfo("Done", "Completed: show power inline"))

        threading.Thread(target=worker, daemon=True).start()