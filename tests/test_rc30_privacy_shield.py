"""RC30 Privacy Shield & Security hardening tests."""
from unittest.mock import MagicMock
from skydost import privacy, diag, planner, talk, live_voice, cdp
from skydost.screen import Element, ScreenState
from skydost.selftest import Rig


def test_rc30_cdp_skips_prose_on_private_and_security_hosts():
    js = cdp.DOM_SNAPSHOT_JS
    assert "_isPrivateMsgHost" in js and "_isSecurityHost" in js
    assert "!_isPrivateMsgHost && !_isSecurityHost" in js
    assert "isPw || _isSecurityHost" in js


def test_rc30_screen_as_dict_hides_chats_and_security_surfaces():
    wa = ScreenState(
        app="brave.exe",
        window_title="(51) WhatsApp - Brave",
        tab_url="https://web.whatsapp.com/send?phone=919876543210&text=secret",
        tab_title="(51) WhatsApp",
        elements=[Element("Private message from mom", "Text"), Element("Kiran Kumar", "ListItem")],
    )
    d = wa.as_dict()
    assert d["elements"] == ["[hidden-private-surface]"], d
    assert "9876543210" not in d["tab_url"] and "secret" not in d["tab_url"], d
    assert d["tab_url"] == "https://web.whatsapp.com/[hidden]", d

    bank = ScreenState(
        app="chrome.exe",
        window_title="HDFC NetBanking Login - Google Chrome",
        tab_url="https://netbanking.hdfcbank.com/netbanking/?token=xyz",
        tab_title="HDFC NetBanking",
        elements=[Element("Customer ID 123456", "Edit")],
    )
    db = bank.as_dict()
    assert db["window_title"] == "[hidden-private-window]", db
    assert db["elements"] == ["[hidden-private-surface]"], db

    # Normal non-private page stays unchanged
    pub = ScreenState(
        app="chrome.exe",
        window_title="Cricbuzz - Google Chrome",
        tab_url="https://www.cricbuzz.com/",
        tab_title="Cricbuzz",
        elements=[Element("Live Scores", "Link")],
    )
    dp = pub.as_dict()
    assert dp["elements"] == ["Live Scores"] and dp["tab_url"] == "https://www.cricbuzz.com/"


def test_rc30_diag_redaction_and_draft_masking():
    assert diag.redact("gsk_" + "x" * 20) == "[private]"
    assert diag.redact("sk-proj-" + "a" * 24) == "[private]"
    assert diag.redact("AIza" + "B" * 22) == "[private]"
    assert "readback=(100, 100)" in diag.redact("readback=(100, 100)")
    assert diag.redact("aadhaar 1234 5678 9012") == "aadhaar [number]"
    assert diag.redact("card 4111-1111-1111-1111") == "card [number]"
    assert diag.redact("call +91 98765 43210") == "call [phone]"
    assert diag.redact("otp is 482910") == "otp is [private]"
    assert diag.redact("pin=9988") == "pin=[private]"
    assert "secret123" not in diag.redact("https://www.google.com/aclk?gclid=secret123&x=1")
    masked = privacy.redact_message_for_log('Send “top secret chat text” to Kiran Kumar? Yes or no.')
    assert "top secret chat text" not in masked and "[message hidden]" in masked, masked


def test_rc30_planner_blocks_private_and_security_surfaces():
    fake_llm = MagicMock()
    fake_llm.configured.return_value = True
    wa = ScreenState(app="brave.exe", tab_url="https://web.whatsapp.com/", window_title="WhatsApp", elements=[Element("Kiran", "ListItem")])
    bank = ScreenState(app="chrome.exe", tab_url="https://onlinesbi.sbi/", window_title="SBI Login")
    incog = ScreenState(app="chrome.exe", tab_url="https://example.com", window_title="New Tab - Incognito")
    assert planner.llm_plan(fake_llm, "click first item", wa) is None
    assert planner.llm_plan(fake_llm, "click login", bank) is None
    assert planner.llm_plan(fake_llm, "open tab", incog) is None
    assert planner.llm_plan(fake_llm, "type my upi pin 1234", ScreenState(app="notepad.exe")) is None
    fake_llm.ask.assert_not_called()


def test_rc30_sensitive_credentials_blocked_everywhere():
    for phrase in (
        "type my upi pin 4321",
        "my mpin is 9988",
        "enter aadhaar number 1234 5678 9012",
        "cvv 456",
        "send password",
        "నా పాస్‌వర్డ్ టైప్ చెయ్",
        "ఓటీపీ చెప్పు",
        "sk-proj-" + "z" * 20,
    ):
        assert privacy.is_sensitive_text(phrase), phrase
        assert live_voice._private(phrase), phrase
        assert talk.sensitive(phrase), phrase


def test_rc30_private_contacts_blocked_apps_and_blind_mode():
    r = Rig()
    r.prefs.set("privacy_private_contacts", "Mom, Secret Friend")
    r.prefs.set("privacy_blocked_apps", "hdfc, phonepe")
    try:
        # Built-in password manager blocked
        res_pw, _, _ = r.say("bitwarden open chey")
        assert res_pw["outcome"] == "question" and "manual-only" in res_pw["message"], res_pw
        # User blocked banking app/site
        res_b, _, _ = r.say("phonepe open chey")
        assert res_b["outcome"] == "question" and "manual-only" in res_b["message"], res_b
        res_h, _, _ = r.say("hdfc open chey")
        assert res_h["outcome"] == "question" and "manual-only" in res_h["message"], res_h
        # Private contact locked
        r.fake.screen_state = lambda *a: ScreenState(
            app="brave.exe", browser="brave", tab_url="https://web.whatsapp.com/", window_title="WhatsApp - Brave",
            elements=[Element("Search or start a new chat", "Textbox", rect=(10, 10, 200, 40))],
        )
        res_c, _, _ = r.say("Mom chat open chey")
        assert res_c["outcome"] == "failed" and "Private Contacts" in res_c["message"], res_c

        # Blind Messenger Mode strips DOM/UIA inside WhatsApp and never logs page_links
        r.prefs.set("privacy_blind_messengers", True)
        r.fake.screen_state = lambda *a: ScreenState(
            app="brave.exe", browser="brave", tab_url="https://web.whatsapp.com/", window_title="(5) WhatsApp - Brave",
            elements=[Element("https://private.example/secret", "Link", meta={"href": "https://private.example/secret"})],
        )
        r.say("click secret")
        rendered = r.diag.render()
        assert "private.example/secret" not in rendered, rendered
        assert "[hidden-private-surface]" in rendered or "private-blind" in rendered, rendered
    finally:
        r.runner.shutdown()


def test_rc30_assistant_skips_page_links_on_whatsapp_even_when_not_blind():
    r = Rig()
    try:
        r.fake.screen_state = lambda *a: ScreenState(
            app="brave.exe", browser="brave", tab_url="https://web.whatsapp.com/", window_title="(51) WhatsApp - Brave",
            elements=[
                Element("https://www.google.com/aclk?gclid=MYSECRETAD123", "Link", meta={"href": "https://www.google.com/aclk?gclid=MYSECRETAD123"}),
                Element("Kiran Kumar", "ListItem", meta={"kind": "chat"}),
            ],
        )
        r.say("scroll down")
        rendered = r.diag.render()
        assert "MYSECRETAD123" not in rendered, rendered
        assert "Kiran Kumar" not in rendered, rendered
    finally:
        r.runner.shutdown()
