"""Tests for the busy guard that stops a task from being started twice.

Found during T-405 (Threading & UI Concurrency Audit): clicking a button 15 times
started 15 tasks, 15 SSH logins and 15 popups. These tests run without a switch or a window.
"""
import threading
from types import SimpleNamespace

from cisco_automator import gui_app
from cisco_automator.gui_app import CiscoGUI


def make_fake_gui():
    # A stand-in for the real window: it records log messages and button state changes.
    log, states = [], []
    gui = SimpleNamespace(_busy=False, _append=log.append, _set_buttons_state=states.append)
    return gui, log, states


def test_first_click_starts_task_and_greys_out_buttons():
    # The first click should be allowed, mark the app busy and disable the buttons.
    gui, log, states = make_fake_gui()
    assert CiscoGUI._start_task(gui) is True
    assert gui._busy is True
    assert states == [gui_app.tk.DISABLED]


def test_second_click_is_ignored_while_busy():
    # Clicking again while a task is running should NOT start a second task.
    gui, log, states = make_fake_gui()
    CiscoGUI._start_task(gui)
    assert CiscoGUI._start_task(gui) is False
    assert log == ["A task is already running. Please wait for it to finish."]


def test_finish_task_turns_buttons_back_on():
    # When the task is done, the app is no longer busy and the buttons work again.
    gui, log, states = make_fake_gui()
    CiscoGUI._start_task(gui)
    CiscoGUI._finish_task(gui)
    assert gui._busy is False
    assert states == [gui_app.tk.DISABLED, gui_app.tk.NORMAL]


def test_buttons_come_back_even_if_task_crashes(monkeypatch):
    # If something goes wrong inside the task, the buttons must still be turned back on.
    monkeypatch.setattr(threading, "excepthook", lambda args: None)  # hide the expected error
    finished = threading.Event()
    gui = SimpleNamespace(after=lambda ms, func: func(), _finish_task=finished.set)

    def broken_task():
        raise RuntimeError("SSH dropped")

    CiscoGUI._run_in_background(gui, broken_task)
    assert finished.wait(timeout=2)


def test_disables_buttons_inside_frames(monkeypatch):
    # The old code missed buttons inside frames. The new code should reach every button.
    class FakeButton:
        def __init__(self):
            self.state = "normal"
        def configure(self, state):
            self.state = state
        def winfo_children(self):
            return []

    class FakeFrame:
        def __init__(self, children):
            self.children = children
        def winfo_children(self):
            return self.children

    monkeypatch.setattr(gui_app.tk, "Button", FakeButton)
    show_version, power_inline = FakeButton(), FakeButton()
    window = FakeFrame([FakeFrame([show_version]), FakeFrame([FakeFrame([power_inline])])])
    gui = SimpleNamespace()
    gui._set_buttons_state = lambda state, widget=None: CiscoGUI._set_buttons_state(gui, state, widget or window)

    gui._set_buttons_state(gui_app.tk.DISABLED)
    assert show_version.state == gui_app.tk.DISABLED
    assert power_inline.state == gui_app.tk.DISABLED


def test_disables_text_boxes_but_not_abort(monkeypatch):
    # Text boxes (like the Interface box) should also be greyed out while a task runs,
    # but the Abort button must stay clickable so the user can stop a cable test.
    class FakeWidget:
        def __init__(self):
            self.state = "normal"
        def configure(self, state):
            self.state = state
        def winfo_children(self):
            return []

    class FakeButton(FakeWidget):
        pass

    class FakeEntry(FakeWidget):
        pass

    class FakeFrame:
        def __init__(self, children):
            self.children = children
        def winfo_children(self):
            return self.children

    monkeypatch.setattr(gui_app.tk, "Button", FakeButton)
    monkeypatch.setattr(gui_app.tk, "Entry", FakeEntry)
    interface_box, cable_button, abort_button = FakeEntry(), FakeButton(), FakeButton()
    window = FakeFrame([FakeFrame([interface_box, cable_button, abort_button])])
    gui = SimpleNamespace(btn_abort=abort_button)
    gui._set_buttons_state = lambda state, widget=None: CiscoGUI._set_buttons_state(gui, state, widget or window)

    gui._set_buttons_state(gui_app.tk.DISABLED)
    assert interface_box.state == gui_app.tk.DISABLED
    assert cable_button.state == gui_app.tk.DISABLED
    assert abort_button.state == "normal"
