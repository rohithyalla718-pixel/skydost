"""One-shot mic diagnostic: speaks for 3s per device, prints peak levels."""
import time
from array import array
import sounddevice as sd

print("MIC TEST mowa — prathi device ki 3 seconds, continuous ga matladuthu undu:")
print("'hello mowa hello mowa' ani chepthune undu\n")
for index, info in enumerate(sd.query_devices()):
    if info["max_input_channels"] < 1:
        continue
    rate = int(info["default_samplerate"]) or 16000
    chunks = bytearray()
    def callback(indata, frames, time_info, status, store=chunks):
        store.extend(bytes(indata))
    try:
        with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16",
                               device=index, callback=callback):
            time.sleep(3)
        samples = array("h")
        samples.frombytes(bytes(chunks[: len(chunks) // 2 * 2]))
        peak = max((abs(s) for s in samples), default=0)
        print(f"[{index}] peak={peak:6d} rate={rate} {info['name']}")
    except Exception as exc:
        print(f"[{index}] ERROR {exc} :: {info['name']}")
print("\nEe window screenshot pampu mowa.")
input("Enter kottu close cheyyadaniki...")
