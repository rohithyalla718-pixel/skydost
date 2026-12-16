import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from skydost.actions import parse_action
from skydost.local_commands import parse_local
from skydost.safety import risk_reason


class TestParseAction(unittest.TestCase):
    def test_click(self):
        a = parse_action('{"type":"click","x":500,"y":250,"reason":"ok button"}')
        self.assertEqual((a.type, a.x, a.y), ("click", 500, 250))

    def test_code_fence_tolerated(self):
        a = parse_action('```json\n{"type":"done","reason":"finished"}\n```')
        self.assertEqual(a.type, "done")

    def test_out_of_bounds_rejected(self):
        with self.assertRaises(ValueError):
            parse_action('{"type":"click","x":1500,"y":10}')

    def test_unknown_type_rejected(self):
        with self.assertRaises(ValueError):
            parse_action('{"type":"run_shell","text":"rm -rf /"}')

    def test_empty_type_text_rejected(self):
        with self.assertRaises(ValueError):
            parse_action('{"type":"type","text":""}')


class TestSafety(unittest.TestCase):
    def test_send_is_risky(self):
        a = parse_action('{"type":"click","x":1,"y":1,"reason":"click Send"}')
        self.assertIsNotNone(risk_reason(a))

    def test_routine_click_is_not_risky(self):
        a = parse_action('{"type":"click","x":1,"y":1,"reason":"open Notepad"}')
        self.assertIsNone(risk_reason(a))


class TestLocalCommands(unittest.TestCase):
    def test_open_notepad_telugu(self):
        actions = parse_local("Notepad open chey mowa")
        self.assertEqual([a.type for a in actions], ["key", "type", "key"])
        self.assertEqual(actions[1].text, "notepad")

    def test_scroll_down_telugu(self):
        actions = parse_local("kinda scroll chey")
        self.assertEqual(actions[0].amount, -5)

    def test_type_text(self):
        actions = parse_local("hello mowa type chey")
        self.assertEqual(actions[0].text, "hello")

    def test_unknown_falls_through(self):
        self.assertIsNone(parse_local("naa assignment PDF ni summarize chey"))


class TestAgentLoop(unittest.TestCase):
    def test_approved_action_executes_after_countdown(self):
        from skydost import agent

        replies = iter([
            '{"type":"key","key":"win+r","reason":"open Run"}',
            '{"type":"done","reason":"finished"}',
        ])

        class FakeProvider:
            def next_action(self, task, screenshot, history):
                return next(replies)

        executed, sleeps = [], []
        original_shot, original_exec = agent.take_screenshot, agent.execute
        agent.take_screenshot = lambda: b"png"
        agent.execute = lambda action: executed.append(action.type)
        try:
            agent.run("Open Notepad", FakeProvider(), execute_actions=True,
                      ask=lambda prompt: "y", countdown=3,
                      sleep=sleeps.append)
        finally:
            agent.take_screenshot, agent.execute = original_shot, original_exec
        self.assertEqual(executed, ["key"])
        self.assertIn(3, sleeps)

    def test_rejected_action_never_executes(self):
        from skydost import agent

        class FakeProvider:
            def next_action(self, task, screenshot, history):
                return '{"type":"click","x":10,"y":10,"reason":"test"}'

        executed = []
        original_shot, original_exec = agent.take_screenshot, agent.execute
        agent.take_screenshot = lambda: b"png"
        agent.execute = lambda action: executed.append(action.type)
        try:
            agent.run("test", FakeProvider(), execute_actions=True,
                      ask=lambda prompt: "n", countdown=0,
                      sleep=lambda s: None)
        finally:
            agent.take_screenshot, agent.execute = original_shot, original_exec
        self.assertEqual(executed, [])


if __name__ == "__main__":
    unittest.main()
