"""RC39 offline checks: complete PDF shortcuts, Tenglish/Roman Telugu/English understanding,
command-label-first context switching, direct allow of all shortcuts (incl. Alt+F4, Shift+Delete,
Win+L, honest Ctrl+Alt+Delete SAS), Page 1 CMD verbs, planner grounding, voice review, and
Keys-First -> Pointer-Navigate hybrid workflow (both keys-pass and keys-fail->pointer fallback)."""
from skydost import shortcuts, instant_ff, lang, planner, live_voice
from skydost.universal import capability
from skydost.screen import ScreenState, Element
from skydost.selftest import Rig
from skydost import skydive_compat as sc

# 1. All 7 PDF sections resolve cleanly across English, Tenglish, Roman Telugu, & chords
CASES = [
    ("quick settings open chey", ["win", "a"], "quick_settings"),
    ("open notification center", ["win", "n"], "notification_center"),
    ("windows search open chey", ["win", "s"], "windows_search"),
    ("win+q", ["win", "q"], "windows_search"),
    ("win+i", ["win", "i"], "windows_settings_key"),
    ("win+e", ["win", "e"], "explorer_key"),
    ("run box open chey", ["win", "r"], "run_dialog"),
    ("power user menu open chey", ["win", "x"], "power_user_menu"),
    ("accessibility settings open chey", ["win", "u"], "accessibility_settings"),
    ("pc lock chey", ["win", "l"], "lock_pc"),
    ("desktop chupinchu", ["win", "d"], "show_desktop"),
    ("desktop peek chey", ["win", ","], "peek_desktop"),
    ("anni chinnadi chey", ["win", "m"], "minimize_all"),
    ("restore minimized windows", ["win", "shift", "m"], "restore_all"),
    ("clipboard history chupi", ["win", "v"], "clipboard_history"),
    ("emoji panel open chey", ["win", "."], "emoji_panel"),
    ("win+;", ["win", ";"], "emoji_panel"),
    ("screen photo teey", ["win", "shift", "s"], "screenshot_snip"),
    ("full screenshot teey", ["win", "printscreen"], "screenshot_full"),
    ("task manager open chey", ["ctrl", "shift", "esc"], "task_manager"),
    ("ctrl+alt+delete", ["ctrl", "alt", "delete"], "security_options"),
    ("laptop specs chupi", ["win", "pause"], "system_about"),
    ("window switch chey", ["alt", "tab"], "switch_app"),
    ("cycle windows", ["alt", "esc"], "cycle_windows"),
    ("ee window moosey", ["alt", "f4"], "window_close_key"),
    ("system menu open chey", ["alt", "space"], "window_system_menu"),
    ("task view open chey", ["win", "tab"], "task_view"),
    ("edama vaipu pettu", ["win", "left"], "snap_left"),
    ("kudi vaipu pettu", ["win", "right"], "snap_right"),
    ("snap layouts chupi", ["win", "z"], "snap_layouts"),
    ("left monitor ki move chey", ["win", "shift", "left"], "move_monitor_prev"),
    ("right monitor ki move chey", ["win", "shift", "right"], "move_monitor_next"),
    ("migatha windows minimize chey", ["win", "home"], "minimize_others"),
    ("kotta desktop", ["win", "ctrl", "d"], "new_virtual_desktop"),
    ("mundu desktop", ["win", "ctrl", "left"], "prev_virtual_desktop"),
    ("next desktop ki vellu", ["win", "ctrl", "right"], "next_virtual_desktop"),
    ("virtual desktop close chey", ["win", "ctrl", "f4"], "close_virtual_desktop"),
    ("taskbar lo 3rd app open chey", ["win", "3"], "taskbar_app_3"),
    ("plain text ga paste chey", ["ctrl", "shift", "v"], "paste_plain"),
    ("padam vetuku", ["ctrl", "f"], "editor_find"),
    ("find and replace", ["ctrl", "h"], "editor_replace"),
    ("oka padam edama vaipuki vellu", ["ctrl", "left"], "word_left"),
    ("oka padam kudi vaipuki vellu", ["ctrl", "right"], "word_right"),
    ("mundu paragraph", ["ctrl", "up"], "para_prev"),
    ("next paragraph ki vellu", ["ctrl", "down"], "para_next"),
    ("line modatiki vellu", ["home"], "line_start"),
    ("line chivariki vellu", ["end"], "line_end"),
    ("document modatiki vellu", ["ctrl", "home"], "doc_start"),
    ("document chivariki vellu", ["ctrl", "end"], "doc_end"),
    ("select character left", ["shift", "left"], "select_char_left"),
    ("select character right", ["shift", "right"], "select_char_right"),
    ("edama padam select chey", ["ctrl", "shift", "left"], "select_word_left"),
    ("kudi padam select chey", ["ctrl", "shift", "right"], "select_word_right"),
    ("line modati varaku select chey", ["shift", "home"], "select_line_start"),
    ("line chivari varaku select chey", ["shift", "end"], "select_line_end"),
    ("edama vaipu padam teesey", ["ctrl", "backspace"], "delete_word_left"),
    ("kudi vaipu padam teesey", ["ctrl", "delete"], "delete_word_right"),
    ("permanent ga delete chey", ["shift", "delete"], "permanent_delete"),
    ("closed tab reopen chey", ["ctrl", "shift", "t"], "browser_reopen_tab"),
    ("new browser window", ["ctrl", "n"], "browser_new_window"),
    ("incognito open chey", ["ctrl", "shift", "n"], "browser_incognito"),
    ("address bar focus chey", ["ctrl", "l"], "browser_address_bar"),
    ("alt+d", ["alt", "d"], "browser_address_bar"),
    ("chivari tab ki vellu", ["ctrl", "9"], "browser_last_tab"),
    ("hard refresh chey", ["ctrl", "shift", "r"], "browser_hard_reload"),
    ("bookmark chey", ["ctrl", "d"], "browser_bookmark"),
    ("browser history chupi", ["ctrl", "h"], "browser_history"),
    ("downloads page open chey", ["ctrl", "j"], "browser_downloads"),
    ("ctrl++", ["ctrl", "="], "browser_zoom_in"),
    ("ctrl+-", ["ctrl", "-"], "browser_zoom_out"),
    ("zoom reset chey", ["ctrl", "0"], "browser_zoom_reset"),
    ("full screen chey", ["f11"], "fullscreen_toggle"),
    ("shift+space", ["shift", "space"], "browser_page_up"),
    ("dev tools open chey", ["ctrl", "shift", "i"], "browser_devtools"),
    ("kotta folder create chey", ["ctrl", "shift", "n"], "explorer_new_folder"),
    ("peru marchu", ["f2"], "explorer_rename"),
    ("vivaralu chupinchu", ["alt", "enter"], "explorer_properties"),
    ("oka folder paiki vellu", ["alt", "up"], "explorer_up"),
    ("preview pane on chey", ["alt", "p"], "explorer_preview"),
    ("explorer search focus chey", ["ctrl", "e"], "explorer_search"),
    ("details view", ["ctrl", "shift", "6"], "explorer_view_6"),
    ("command history popup", ["f7"], "terminal_history_popup"),
    ("help open chey", ["f1"], "key_help"),
    ("f6", ["f6"], "cycle_elements"),
    ("menu bar focus chey", ["f10"], "menu_bar"),
    ("right click menu open chey", ["shift", "f10"], "context_menu"),
    ("magnifier zoom penchu", ["win", "="], "magnifier_in"),
    ("win+-", ["win", "-"], "magnifier_out"),
    ("magnifier close chey", ["win", "esc"], "magnifier_exit"),
    ("narrator toggle chey", ["win", "ctrl", "enter"], "narrator_toggle"),
    ("voice typing start chey", ["win", "h"], "voice_typing"),
    ("color filter toggle chey", ["win", "ctrl", "c"], "color_filters"),
]

for phrase, expected_keys, expected_id in CASES:
    got = shortcuts.resolve_shortcut(phrase)
    assert got is not None, f"Failed to resolve: {phrase!r}"
    assert got["keys"] == expected_keys, f"{phrase!r}: expected keys {expected_keys}, got {got['keys']}"
    assert got["shortcut_id"] == expected_id, f"{phrase!r}: expected id {expected_id}, got {got['shortcut_id']}"
print(f"PASS all {len(CASES)} English/Tenglish/Roman Telugu shortcut resolutions")

# 2. Context-aware disambiguation: COMMAND LABEL FIRST, foreground app fallback second
assert shortcuts.resolve_shortcut("ctrl+h", app="chrome.exe")["shortcut_id"] == "browser_history"
assert shortcuts.resolve_shortcut("ctrl+h", app="notepad.exe")["shortcut_id"] == "editor_replace"
assert shortcuts.resolve_shortcut("ctrl+shift+n", app="explorer.exe")["shortcut_id"] == "explorer_new_folder"
assert shortcuts.resolve_shortcut("ctrl+shift+n", app="chrome.exe")["shortcut_id"] == "browser_incognito"
assert shortcuts.resolve_shortcut("f12", app="chrome.exe")["shortcut_id"] == "browser_devtools"
assert shortcuts.resolve_shortcut("f12", app="winword.exe")["shortcut_id"] == "office_save_as"
# Explicit command label overrides missing or mismatched app detection!
assert shortcuts.resolve_shortcut("explorer ctrl+shift+n", app="")["shortcut_id"] == "explorer_new_folder"
assert shortcuts.resolve_shortcut("explorer ctrl+shift+n", app="chrome.exe")["shortcut_id"] == "explorer_new_folder"
assert shortcuts.resolve_shortcut("ctrl+shift+n incognito", app="explorer.exe")["shortcut_id"] == "browser_incognito"
assert shortcuts.resolve_shortcut("ctrl+h replace", app="chrome.exe")["shortcut_id"] == "editor_replace"
assert shortcuts.resolve_shortcut("browser ctrl+h", app="notepad.exe")["shortcut_id"] == "browser_history"
assert shortcuts.resolve_shortcut("office f12", app="chrome.exe")["shortcut_id"] == "office_save_as"
assert shortcuts.resolve_shortcut("browser f12", app="winword.exe")["shortcut_id"] == "browser_devtools"
assert shortcuts.resolve_shortcut("kotta folder create chey", app="chrome.exe")["shortcut_id"] == "explorer_new_folder"
assert shortcuts.resolve_shortcut("incognito open chey", app="explorer.exe")["shortcut_id"] == "browser_incognito"
assert instant_ff.match_instant("incognito open chey", app="notepad.exe") is None
assert instant_ff.match_instant("incognito open chey", app="chrome.exe") is not None
assert instant_ff.match_instant("preview pane on chey", app="notepad.exe") is None
assert instant_ff.match_instant("preview pane on chey", app="explorer.exe") is not None
assert instant_ff.match_instant("explorer ctrl+shift+n", app="notepad.exe") is not None
print("PASS command-label-first switching & scope guards")

# 3. Page 1 PDF CMD verbs
assert lang.parse("open_app chrome")[0].kind == "open_app"
assert lang.parse("web_search bing python tutorial")[0].kind == "site_search"
assert lang.parse("web_search bing python tutorial")[0].args == {"site": "bing", "query": "python tutorial"}
assert lang.parse("window maximize Chrome")[0].args == {"action": "maximize", "app_hint": "Chrome"}
assert lang.parse("window focus Notepad")[0].kind == "window_focus"
assert lang.parse("click 400 300")[0].args == {"x": 400, "y": 300, "button": "left", "count": 1}
assert lang.parse("double_click 250 180")[0].args == {"x": 250, "y": 180, "button": "left", "count": 2}
assert lang.parse("right_click 120 90")[0].args == {"x": 120, "y": 90, "button": "right", "count": 1}
assert lang.parse('click_name "Downloads"')[0].args["target"] == "Downloads"
assert lang.parse("choose 2")[0].args == {"n": 2}
assert lang.parse('type "నమస్కారం"')[0].args == {"text": "నమస్కారం"}
assert lang.parse("hotkey ctrl+a")[0].args["keys"] == ["ctrl", "a"]
assert lang.parse("hotkey win+x")[0].args["keys"] == ["win", "x"]
assert lang.parse("press enter")[0].args["keys"] == ["enter"]
assert lang.parse("press_key backspace")[0].args["keys"] == ["backspace"]
assert lang.parse("scroll down 2")[0].args == {"direction": "down", "amount": 2}
print("PASS Page 1 PDF CMD verbs")

# 4. Planner allowlist & grounding
assert planner.grounded({"do": "shortcut", "shortcut_id": "snap_left"}, "arrange window") is True
assert planner.grounded({"do": "shortcut", "shortcut_id": "permanent_delete"}, "clean up") is False
assert planner.grounded({"do": "shortcut", "shortcut_id": "lock_pc"}, "bye") is False
assert planner.grounded({"do": "shortcut", "shortcut_id": "window_close_key"}, "close") is False
assert planner.grounded({"do": "shortcut", "shortcut_id": "nonexistent"}, "test") is False
assert capability("shortcut", "notepad.exe")[0] is True
assert sc.SHORTCUTS["snap_left"] == ("win", "left")
assert sc.SHORTCUTS["permanent_delete"] == ("shift", "delete")
print("PASS planner allowlist & skydive_compat SHORTCUTS")

# 5. Voice review & negation protection
for cmd in (
    "kotta folder create chey",
    "edama vaipu pettu",
    "kudi vaipu padam teesey",
    "vivaralu chupinchu",
    "magnifier zoom penchu",
    "incognito open chey",
    "hotkey win+x",
    "permanent ga delete chey",
    "ee window moosey",
    "pc lock chey",
    "chivari tab ki vellu",
):
    assert live_voice.review(cmd) == "ok", f"voice review rejected: {cmd!r} -> {live_voice.review(cmd)}"
assert live_voice.review("Chrome open cheyaku") == "cancel"
assert live_voice.review("permanent ga delete cheyaku") == "cancel"
print("PASS live_voice review & negation protection")

# 6. End-to-end execution in Rig
r = Rig()
try:
    f = r.fake
    f.simulate_window_keys = True
    r.say("chrome open chey")
    res_snap, _, _ = r.say("edama vaipu pettu", voice=True)
    assert res_snap["outcome"] == "done" and f.window_snapped == "left", (res_snap, f.keystrokes)

    res_vd, _, _ = r.say("kotta desktop", voice=True)
    assert res_vd["outcome"] == "done" and f.virtual_desktops == 2, (res_vd, f.virtual_desktops)

    res_inc, _, _ = r.say("incognito open chey", voice=True)
    assert res_inc["outcome"] == "done" and f.browser_state["incognito"] == 1, res_inc

    res_hr, _, _ = r.say("hard refresh chey", voice=True)
    assert res_hr["outcome"] == "done" and f.browser_state["hard_reloads"] == 1, res_hr

    res_bm, _, _ = r.say("bookmark chey", voice=True)
    assert res_bm["outcome"] == "done" and f.browser_state["bookmarks"] == 1, res_bm

    res_dl, _, _ = r.say("downloads page open chey", voice=True)
    assert res_dl["outcome"] == "done" and f.browser_state["downloads"] == 1, res_dl

    res_fs, _, _ = r.say("full screen chey", voice=True)
    assert res_fs["outcome"] == "done" and f.browser_state["fullscreen"] is True, res_fs

    res_dt, _, _ = r.say("dev tools open chey", voice=True)
    assert res_dt["outcome"] == "done" and f.browser_state["devtools"] is True, res_dt

    # Keys-first window maximize (verified via Win+Up without mouse click!)
    f.clicked.clear()
    res_max, _, _ = r.say("window maximize Chrome")
    assert res_max["outcome"] == "done" and f.caption_state == "maximize" and not f.clicked, (res_max, f.clicked)

    # Keys-first close via Alt+F4 directly
    res_af4, _, _ = r.say("ee window moosey", voice=True)
    assert res_af4["outcome"] == "done" and "alt+f4" in f.keystrokes, (res_af4, f.keystrokes)

    # Explorer shortcuts
    r.say("explorer open chey")
    res_nf, _, _ = r.say("kotta folder create chey", voice=True)
    assert res_nf["outcome"] == "done" and f.explorer_state["new_folders"] == 1, res_nf
    res_pv, _, _ = r.say("preview pane on chey", voice=True)
    assert res_pv["outcome"] == "done" and f.explorer_state["preview"] is True, res_pv
    res_pr, _, _ = r.say("vivaralu chupinchu", voice=True)
    assert res_pr["outcome"] == "done" and f.explorer_state["properties"] == 1, res_pr
    res_up, _, _ = r.say("oka folder paiki vellu", voice=True)
    assert res_up["outcome"] == "done" and f.explorer_state["up"] == 1, res_up

    # Label-driven chord switch inside Explorer: "ctrl+shift+n incognito" picks Incognito label!
    res_lbl, _, _ = r.say("ctrl+shift+n incognito", voice=True)
    assert res_lbl["outcome"] == "done" and "Incognito" in res_lbl["message"], res_lbl

    # Direct destructive shortcut Shift+Delete allowed
    res_sd, _, _ = r.say("permanent ga delete chey", voice=True)
    assert res_sd["outcome"] == "done" and "shift+delete" in f.keystrokes, (res_sd, f.keystrokes)

    # Win+L allowed directly via LockWorkStation()
    res_lk, _, _ = r.say("pc lock chey", voice=True)
    assert res_lk["outcome"] == "done" and f.locked is True and "Locking PC" in res_lk["message"], res_lk

    # Ctrl+Alt+Delete returns honest OS SAS limitation message
    res_sas, _, _ = r.say("ctrl+alt+delete")
    assert res_sas["outcome"] == "failed" and "physical keyboards" in res_sas["message"], res_sas

    # Coordinate click CMD verb
    res_clk, _, _ = r.say("click 400 300")
    assert res_clk["outcome"] == "done" and f.pointer_clicks[-1] == (400, 300, "left", 1), (res_clk, f.pointer_clicks)
    res_dclk, _, _ = r.say("double_click 220 150")
    assert res_dclk["outcome"] == "done" and f.pointer_clicks[-1] == (220, 150, "left", 2), res_dclk

    # Accessibility shortcuts
    res_mag, _, _ = r.say("magnifier zoom penchu", voice=True)
    assert res_mag["outcome"] == "done" and f.magnifier_zoom == 200, res_mag
    res_nar, _, _ = r.say("narrator toggle chey", voice=True)
    assert res_nar["outcome"] == "done" and f.narrator_on is True, res_nar
    res_cf, _, _ = r.say("color filter toggle chey", voice=True)
    assert res_cf["outcome"] == "done" and f.color_filters_on is True, res_cf
    res_vt, _, _ = r.say("voice typing start chey", voice=True)
    assert res_vt["outcome"] == "done" and f.voice_typing_on is True, res_vt
    print("PASS end-to-end RC39 direct shortcut execution")
finally:
    r.runner.shutdown()

# 7. Hybrid Keys-First -> Pointer Fallback test
r2 = Rig()
try:
    f2 = r2.fake
    f2.simulate_window_keys = False
    r2.say("chrome open chey")
    f2.clicked.clear()
    res_fb, _, _ = r2.say("maximize")
    assert res_fb["outcome"] == "done" and "win+up" in f2.keystrokes and "Maximize" in f2.clicked, (res_fb, f2.keystrokes, f2.clicked)

    f2.simulate_shortcut_fail.add("ctrl+shift+n")
    f2.focused_app = "explorer.exe"
    def ss_exp(with_elements=False):
        return ScreenState(
            app="explorer.exe",
            window_title="Downloads - File Explorer",
            elements=[Element("New folder", "Button", rect=(20, 80, 120, 110))] if with_elements else [],
        )
    f2.screen_state = ss_exp
    f2.clicked.clear()
    res_pt_fb, _, _ = r2.say("kotta folder create chey", voice=True)
    assert res_pt_fb["outcome"] == "done" and "pointer click" in res_pt_fb["message"].lower() and "New folder" in f2.clicked, (res_pt_fb, f2.clicked)
    print("PASS hybrid Keys-First -> Pointer Fallback")
finally:
    r2.runner.shutdown()
