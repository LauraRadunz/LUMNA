import sounddevice as sd

sd.default.device = (1, 3)

print(sd.query_devices(sd.default.device[0]))

audio = sd.rec(
    int(3 * 16000),
    samplerate=16000,
    channels=1,
    dtype="float32"
)

sd.wait()

print("Volume capturado:", abs(audio).max())