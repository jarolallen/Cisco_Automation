
"""GUI for generating Cisco interface range commands without executing them."""
import threading
import tkinter as tk
from tkinter import messagebox

from . import core, interface_range


COMMANDS = {
    "PoE status": "show power inline",
    "VLAN": "show interfaces status",
    "AP model": "show cdp neighbors detail",
}


def select_interfaces(filter_type, value, output):
    """Find matching interfaces using the selected filter."""
    if filter_type == "PoE status":
        return interface_range.filter_interfaces_by_poe(
            core.parse_power_inline(output), value
        )

    if filter_type == "VLAN":
        return interface_range.filter_interfaces_by_vlan(
            interface_range.parse_interface_status(output), value
        )

    if filter_type == "AP model":
        return interface_range.filter_interfaces_by_ap_model(
            interface_range.parse_cdp_neighbors_detail(output), value
        )

    raise ValueError(f"Unknown filter: {filter_type}")


def open_interface_range_dialog(app):
    """Let the user generate and preview Cisco interface range commands."""
    dialog = tk.Toplevel(app)
    dialog.title("Generate Interface Ranges")
    dialog.geometry("420x280")
    dialog.transient(app)

    tk.Label(dialog, text="Filter interfaces by:").pack(
        anchor=tk.W, padx=12, pady=(12, 2)
    )

    filter_type = tk.StringVar(dialog, value="PoE status")
    tk.OptionMenu(dialog, filter_type, *COMMANDS).pack(
        anchor=tk.W, padx=12
    )

    tk.Label(dialog, text="Filter value (e.g. on, 20, C9130AXI):").pack(
        anchor=tk.W, padx=12, pady=(8, 2)
    )

    filter_entry = tk.Entry(dialog, width=35)
    filter_entry.pack(anchor=tk.W, padx=12)

    tk.Label(dialog, text="Maximum ranges per command:").pack(
        anchor=tk.W, padx=12, pady=(8, 2)
    )

    max_entry = tk.Entry(dialog, width=8)
    max_entry.insert(0, "5")
    max_entry.pack(anchor=tk.W, padx=12)

    tk.Label(
        dialog,
        text="Preview only: configuration commands are not executed."
    ).pack(anchor=tk.W, padx=12, pady=(8, 2))

    def generate():
        value = filter_entry.get().strip()
        mode = filter_type.get()

        if not value:
            messagebox.showwarning(
                "Missing filter", "Enter a filter value.", parent=dialog
            )
            return
        # Reject invalid VLAN IDs before attempting an SSH connection
        if mode == "VLAN":
            try:
                interface_range.validate_vlan_id(value)
            except ValueError as exc:
                messagebox.showwarning(
                    "Invalid VLAN", str(exc), parent=dialog
                )
                return

        try:
            max_ranges = int(max_entry.get())
            if max_ranges < 1:
                raise ValueError()
        except ValueError:
            messagebox.showwarning(
                "Invalid limit",
                "Maximum ranges must be a positive integer.",
                parent=dialog,
            )
            return

        ips = app._get_device_list()
        if not ips:
            return

        secret = app.enable_entry.get().strip() or None
        generate_button.configure(state=tk.DISABLED)
        app._append(f"Generating interface ranges using {mode}: {value}")

        def worker():
            for ip in ips:
                try:
                    raw = core.run_command_on_device(
                        ip, app.username, app.password,
                        COMMANDS[mode], secret=secret
                    )

                    if not raw or raw.startswith("ERROR"):
                        result = f"{ip}: {raw or 'No switch output returned'}"
                    else:
                        interfaces = select_interfaces(mode, value, raw)
                        commands = interface_range.build_interface_range_commands(
                            interfaces, max_ranges=max_ranges
                        )

                        if not commands:
                            result = f"{ip}: No interfaces matched {mode}={value}"
                        else:
                            result = (
                                f"{ip} - generated commands (NOT executed):\n"
                                + "\n".join(commands)
                            )

                            filename = core.save_output(
                                ip,
                                f"generated_interface_ranges_{mode.replace(' ', '_')}",
                                "\n".join(commands),
                            )

                            result += f"\nSaved to {filename}"

                except Exception as exc:
                    result = f"{ip}: Could not generate ranges: {exc}"

                app.after(0, lambda text=result: app._append(text))

            def finish():
                if generate_button.winfo_exists():
                    generate_button.configure(state=tk.NORMAL)

            app.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    generate_button = tk.Button(
        dialog,
        text="Generate Range Commands",
        command=generate
    )
    generate_button.pack(anchor=tk.W, padx=12, pady=(8, 6))
