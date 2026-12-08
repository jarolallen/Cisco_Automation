"""Tests for the Cable Diagnostics feature. These run without a switch.

GOOD_CABLE is real output from our Project-LabSwitch (the AP cable on Gi1/0/1).
BAD_CABLE follows the same format, with problems added to test the error path.
"""
from unittest.mock import Mock, patch

from cisco_automator import cable_diagnostics
from cisco_automator.cable_diagnostics import is_valid_interface, parse_tdr, summarize_tdr, explain_status, tdr_finished, command_rejected

GOOD_CABLE = """
TDR test last run on: November 07 21:59:36

Interface   Speed Local pair Pair length        Remote pair Pair status
---------   ----- ---------- ------------------ ----------- --------------------
Gi1/0/1     1000M Pair A     24   +/- 10 meters Pair A      Normal
                  Pair B     24   +/- 10 meters Pair B      Normal
                  Pair C     24   +/- 10 meters Pair C      Normal
                  Pair D     24   +/- 10 meters Pair D      Normal
"""

BAD_CABLE = """
TDR test last run on: November 07 16:42:30

Interface Speed Local pair Pair length        Remote pair Pair status
--------- ----- ---------- ------------------ ----------- --------------------
Gi1/0/3   100M  Pair A     12   +/- 10 meters Pair A      Normal
                Pair B     12   +/- 10 meters Pair B      Normal
                Pair C     7    +/- 10 meters N/A         Open
                Pair D     N/A                N/A         Short
"""


def test_accepts_real_interface_names():
    # These are the kinds of names we type on the switch every day.
    assert is_valid_interface("Gi1/0/1")
    assert is_valid_interface("GigabitEthernet1/0/24")
    assert is_valid_interface("Te1/0/48")
    assert is_valid_interface("gigabitEthernet 1/0/1")


def test_blocks_bad_interface_names():
    # Anything that is not an interface name should be blocked before it reaches the switch.
    assert not is_valid_interface("")
    assert not is_valid_interface("Gi1/0/1 ; reload")
    assert not is_valid_interface("Vlan20")


def test_reads_all_four_pairs():
    # A copper cable has 4 pairs, so we should get A, B, C and D back.
    pairs = parse_tdr(GOOD_CABLE)
    assert [p["pair"] for p in pairs] == ["Pair A", "Pair B", "Pair C", "Pair D"]


def test_reads_pair_length_and_status():
    # The AP cable on Gi1/0/1 is about 24 meters and every pair is Normal.
    pair = parse_tdr(GOOD_CABLE)[0]
    assert pair["length"] == "24 +/- 10 meters"
    assert pair["status"] == "Normal"


def test_good_cable_summary():
    # All 4 pairs Normal means the cable is good.
    summary = summarize_tdr(parse_tdr(GOOD_CABLE))
    assert summary["pairs_tested"] == 4
    assert summary["cable_ok"] is True
    assert summary["problem_pairs"] == []


def test_bad_cable_summary():
    # Pair C is Open and Pair D is Short, so the cable is bad.
    summary = summarize_tdr(parse_tdr(BAD_CABLE))
    assert summary["cable_ok"] is False
    assert [(p["pair"], p["status"]) for p in summary["problem_pairs"]] == [("Pair C", "Open"), ("Pair D", "Short")]


def test_explains_status():
    # The app should tell the engineer what each status means.
    assert explain_status("Short").startswith("Wires are touching")
    assert explain_status("Normal") == "Pair is good"


NOT_DONE_YET = """
Interface   Speed Local pair Pair length        Remote pair Pair status
---------   ----- ---------- ------------------ ----------- --------------------
Gi1/0/1     1000M Pair A     N/A                N/A         Not Completed
                  Pair B     N/A                N/A         Not Completed
                  Pair C     N/A                N/A         Not Completed
                  Pair D     N/A                N/A         Not Completed
"""


def test_waits_when_result_not_ready():
    # If we check too early, the pairs say "Not Completed", so the app should keep waiting.
    assert tdr_finished(NOT_DONE_YET) is False


def test_knows_when_result_is_ready():
    # Once every pair has a real result (good or bad), the test is done.
    assert tdr_finished(GOOD_CABLE) is True
    assert tdr_finished(BAD_CABLE) is True


def test_error_text_gives_no_pairs():
    # If the switch can't be reached, the error message should not be read as pairs.
    pairs = parse_tdr("ERROR connecting to 192.0.2.1: TCP connection to device failed.")
    assert pairs == []
    assert summarize_tdr(pairs)["cable_ok"] is False

def test_detects_rejected_command():
    # Cisco error messages start with "%". A normal "test started" message is not an error.
    assert command_rejected("% Invalid input detected at '^' marker.") is True
    assert command_rejected("% Incomplete command.") is True
    assert command_rejected("TDR test started on interface Gi1/0/1") is False


def test_rejected_test_does_not_show_old_result():
    # Found by Francesca: if the switch rejects the TDR test, the show command can still return
    # an OLD good result. The app must report an error instead of saying the cable looks good.
    fake_connection = Mock()
    fake_connection.send_command_timing.return_value = "% Invalid input detected at '^' marker."
    fake_connection.send_command.return_value = GOOD_CABLE  # old result still on the switch

    with patch.object(cable_diagnostics, "ConnectHandler", return_value=fake_connection):
        result = cable_diagnostics.run_cable_test("192.0.2.250", "testuser", "testpassword", "Gi1/0/1",
                                                  first_wait=0, max_wait=0)

    assert result.startswith("ERROR")
    assert "Invalid input" in result
    # We stopped before reading the old result, and still closed the SSH session.
    fake_connection.send_command.assert_not_called()
    assert fake_connection.disconnect.called

def test_abort_stops_cable_test():
    # If the user clicks Abort during the 15 second wait, the test stops, closes the SSH session,
    # and does not read or show any result.
    import threading
    fake_connection = Mock()
    fake_connection.send_command_timing.return_value = "TDR test started on interface Gi1/0/1"
    fake_connection.send_command.return_value = GOOD_CABLE
    cancel = threading.Event()
    cancel.set()  # Abort already clicked

    with patch.object(cable_diagnostics, "ConnectHandler", return_value=fake_connection):
        result = cable_diagnostics.run_cable_test("192.0.2.250", "testuser", "testpassword", "Gi1/0/1",
                                                  cancel=cancel)

    assert result == cable_diagnostics.ABORTED
    fake_connection.send_command.assert_not_called()
    assert fake_connection.disconnect.called


def test_abort_during_wait_returns_quickly():
    # Clicking Abort partway through the wait should stop the test in well under the 15 second wait.
    import threading
    import time
    fake_connection = Mock()
    fake_connection.send_command_timing.return_value = "TDR test started on interface Gi1/0/1"
    cancel = threading.Event()
    threading.Timer(0.2, cancel.set).start()  # user clicks Abort after 0.2 seconds

    start = time.time()
    with patch.object(cable_diagnostics, "ConnectHandler", return_value=fake_connection):
        result = cable_diagnostics.run_cable_test("192.0.2.250", "testuser", "testpassword", "Gi1/0/1",
                                                  cancel=cancel)

    assert result == cable_diagnostics.ABORTED
    assert time.time() - start < 2
