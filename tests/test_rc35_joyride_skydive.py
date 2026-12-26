"""RC35 tests: Joyride 0.1.27 / Desktop Skydive commands, palette, timing, editor guards & safety."""
import time
from skydost import skydive_compat as sc
from skydost.universal import parse_universal, capability
from skydost.selftest import Rig


def test_rc35_palette_and_timing_constants():
    assert sc.TIMING["skydiveHoldMs"] == 10000
    assert sc.TIMING["announcementMs"] == 6500
    assert sc.TIMING["skydiveCallMs"] == 600000
    assert sc.ink_color("orange") == "#ff8d28"
    assert sc.ink_color("pink") == "#ff2d55"
    assert sc.ink_color("blue") == "#0088ff"
    assert sc.ink_color("green") == "#34c759"
    assert sc.ink_color("#12ABcd") == "#12abcd"
    assert sc.ink_color("unknown", default="white") == "#ffffff"


def test_rc35_ink_marks_lifecycle_and_validation():
    im = sc.InkMarks(superseded_s=2.5, max_captions=2, max_marks=64)
    im.add_caption("first", sc.MarkBox(10, 10, 100, 40), 10.0)
    im.add_caption("second", sc.MarkBox(200, 200, 300, 240), 11.0)
    assert im.items() == ["first", "second"]
    # Adding a non-overlapping caption sets first caption expiry to 11.0+2.5=13.5 -> pruned at 13.6
    assert im.prune(13.6) is True
    assert im.items() == ["second"]
    # Intersecting caption replaces immediately
    im.add_caption("second-updated", sc.MarkBox(210, 210, 310, 250), 14.0)
    assert im.items() == ["second-updated"]
    im.add_stroke("s1", 14.0)
    assert len(im) == 2
    assert im.clear() is True and len(im) == 0

    # validate_ink checks bounds & tool names
    ink = sc.validate_ink({"type": "computer.ink", "tool": "pen3", "color": "orange", "points": ["10,20", "100,200"]}, 1920, 1080)
    assert ink["color"] == "#ff8d28" and ink["xy"] == [10, 20, 100, 200]
    lbl = sc.validate_ink({"type": "computer.ink", "tool": "text1", "text": "Click here", "color": "pink", "points": ["50,60"]}, 1920, 1080)
    assert lbl["color"] == "#ff2d55" and lbl["text"] == "Click here"
    assert sc.validate_ink({"type": "computer.annotations.clear"}, 1920, 1080) == {"clear": True}
    for bad in (
        {"type": "computer.ink", "tool": "eraser", "points": ["10,20"]},
        {"type": "computer.ink", "tool": "pen2", "points": ["2000,10"]},
        {"type": "computer.ink", "tool": "text1", "text": "  ", "points": ["10,10"]},
    ):
        try:
            sc.validate_ink(bad, 1920, 1080)
            raise AssertionError(f"Should reject {bad}")
        except sc.InvalidSkydiveCommand:
            pass


def test_rc35_skydive_command_decoder_and_editor_guard():
    # Move -> click -> scroll -> hotkey -> text -> sleep -> stop
    mv = sc.translate_skydive_command({"type": "computer.move", "x": {"absolute": 300}, "y": {"absolute": 400}})
    assert mv == {"action": "move", "x": 300, "y": 400}
    mv_rel = sc.translate_skydive_command({"type": "computer.move", "x": {"relative": 50}, "y": {"relative": -20}}, cursor=(300, 400))
    assert mv_rel == {"action": "move", "x": 350, "y": 380}
    assert sc.translate_skydive_command({"type": "computer.click", "button": "left"}) == {"action": "click", "button": "left"}
    assert sc.translate_skydive_command({"type": "computer.double_click", "button": "left"}) == {"action": "click", "button": "double"}
    assert sc.translate_skydive_command({"type": "computer.scroll", "dx": 0, "dy": 0}) == {"action": "noop"}
    assert sc.translate_skydive_command({"type": "computer.hotkey", "name": "select_all"}) == {"action": "key", "keys": ["ctrl", "a"]}
    assert sc.translate_skydive_command({"type": "computer.hotkey", "name": "redo"}) == {"action": "key", "keys": ["ctrl", "shift", "z"]}
    assert sc.translate_skydive_command({"type": "computer.press", "key": "forward_delete"}) == {"action": "key", "keys": ["delete"]}
    assert sc.translate_skydive_command({"type": "computer.press", "key": "cmd+right"}) == {"action": "key", "keys": ["end"]}
    assert sc.translate_skydive_command({"type": "computer.press", "key": "option+left"}) == {"action": "key", "keys": ["ctrl", "left"]}
    assert sc.translate_skydive_command({"type": "computer.text", "text": "Hello SkyDost"}) == {"action": "type", "text": "Hello SkyDost"}
    assert sc.translate_skydive_command({"type": "computer.sleep", "ms": 200}) == {"action": "sleep", "ms": 200}
    assert sc.translate_skydive_command({"type": "computer.hangup"}) == {"action": "hangup", "terminal": True}

    # Invalid sleep (>=10s) and oversized text rejected
    for bad in (
        {"type": "computer.sleep", "ms": 10000},
        {"type": "computer.text", "text": "x" * 8193},
        {"type": "computer.click", "x": 10, "y": 20, "button": "left"},
    ):
        try:
            sc.translate_skydive_command(bad)
            raise AssertionError(f"Should reject {bad}")
        except sc.InvalidSkydiveCommand:
            pass

    # EditorGuard prevents duplicate erase after Ctrl+A -> BackSpace
    eg = sc.EditorGuard()
    eg.record_keys(("ctrl", "a"))
    assert eg.filter_keys(("backspace",)) == ("backspace",)
    eg.record_keys(("backspace",))
    assert eg.filter_keys(("backspace",)) is None
    assert eg.filter_keys(("delete",)) is None
    eg.record_keys(("ctrl", "v"))
    assert eg.filter_keys(("backspace",)) == ("backspace",)


def test_rc35_command_tracker_and_error_categorizer():
    now = [100.0]
    tr = sc.CommandTracker(clock=lambda: now[0])
    tr.accept_id("c1")
    try:
        tr.accept_id("c1")
        raise AssertionError("Duplicate command_id must raise")
    except sc.InvalidSkydiveCommand:
        pass
    assert tr.accept_scroll_stamp(500) is True
    assert tr.accept_scroll_stamp(500) is False
    tr.hold_started_at = 100.0
    now[0] = 105.0
    assert tr.check_hold_expired() is False
    now[0] = 111.0
    assert tr.check_hold_expired() is True
    tr.safety_event({"type": "computer.safety.started", "check_id": "chk1"})
    tr.safety_event({"type": "computer.safety.finished", "check_id": "chk1", "outcome": "allowed"})

    # Error categorizer never echoes raw message or secrets
    assert sc.categorize_service_error(403, "sk-secret-value") == "access"
    assert sc.categorize_service_error(429, '{"error":{"code":"usage_limit_reached"}}') == "usage_limit"
    assert sc.categorize_service_error(400, "skydive access required") == "entitlement"
    assert sc.categorize_service_error(400, "unsupported platform android") == "platform"
    assert "sk-secret" not in sc.categorize_service_error(400, "sk-secret-value")


def test_rc35_cursor_idle_continuity():
    idle = sc.CursorIdle()
    assert abs(idle.angle(0.0)) < 1e-6
    assert abs(idle.angle(1200.0)) > 1.0  # rocks gently after resting
    idle.move(1200.0, 200.0)
    a_during = abs(idle.angle(1350.0))
    assert a_during < 0.05  # smoothly damped to 0 during glide!


def test_rc35_natural_voice_commands_in_rig():
    assert parse_universal("word left")["keys"] == ["ctrl", "left"]
    assert parse_universal("word right")["keys"] == ["ctrl", "right"]
    assert parse_universal("line start")["keys"] == ["home"]
    assert parse_universal("line end")["keys"] == ["end"]
    assert parse_universal("select word right")["keys"] == ["ctrl", "shift", "right"]
    assert parse_universal("document start")["keys"] == ["ctrl", "home"]
    assert parse_universal("document end")["keys"] == ["ctrl", "end"]
    assert parse_universal("forward delete")["keys"] == ["delete"]
    assert parse_universal("clear annotations") == {"action": "clear_annotations"}
    assert capability("clear_annotations", "notepad.exe")[0] is True

    r = Rig()
    try:
        r.say("notepad open chey")
        res_cl, _, _ = r.say("clear drawings")
        assert res_cl["outcome"] == "done" and any(k == "ink" and d.get("clear") for k, d in r.events), (res_cl, r.events)

        res_m, _, _ = r.say("mute microphone")
        assert res_m["outcome"] == "done" and r.prefs.get("wake") is False, res_m
        res_u, _, _ = r.say("unmute microphone")
        assert res_u["outcome"] == "done" and r.prefs.get("wake") is True, res_u

        res_w, _, _ = r.say("word left")
        assert res_w["outcome"] == "done" and "ctrl+left" in r.fake.keystrokes, (res_w, r.fake.keystrokes)
        res_e, _, _ = r.say("select to line end")
        assert res_e["outcome"] == "done" and "shift+end" in r.fake.keystrokes, (res_e, r.fake.keystrokes)
    finally:
        r.runner.shutdown()
