"""Voice function call -> RC engine, with a fake socket and a simulated desktop."""
import asyncio, json, time
from skydost import v253_voice as v
from skydost.selftest import Rig

sent = []

class WS:
    def __init__(self):
        self.q = [{"toolCall": {"functionCalls": [{"id": "1", "name": "run_command", "args": {"command": "open notepad"}}]}}]
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def send(self, m): sent.append(json.loads(m))
    async def recv(self):
        if self.q: return json.dumps(self.q.pop(0))
        await asyncio.sleep(5)

rig = Rig()

def tool(command):
    task = rig.runner.submit(command, "v253_live")
    while not task.finished: time.sleep(.02)
    return {"outcome": task.data.get("outcome", "failed")}

ctl = v.V253LiveController(get_api_key_fn=lambda: "k" * 30, on_commands=lambda *a: None,
                           on_tool=tool, play_audio=False, ws_connect=lambda url: WS())
ctl.start(mic=False)
end = time.time() + 20
while time.time() < end and not any("toolResponse" in m for m in sent): time.sleep(.05)
ctl.stop()
reply = [m for m in sent if "toolResponse" in m][0]["toolResponse"]["functionResponses"][0]
assert reply["response"] == {"outcome": "done"}, reply
assert sent[0]["setup"]["tools"] == v.RUN_COMMAND_TOOL
assert sent[0]["setup"]["model"] == "models/gemini-live-1"
print("PASS voice function call runs the command and reports the real outcome")
