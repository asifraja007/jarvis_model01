import os
from pathlib import Path


def listen(lang, cancelled):
    import speech_recognition as sr
    recognizer = sr.Recognizer()
    recognizer.operation_timeout = 12
    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source, duration=0.35)
        # Short reads allow the privacy toggle to release the microphone promptly.
        import time
        from collections import deque
        from array import array
        frames = []
        lead = deque(maxlen=5)
        started = None
        last_voice = time.monotonic()
        deadline = last_voice + 5
        while not cancelled.is_set():
            now = time.monotonic()
            if started is None and now > deadline:
                raise ValueError("No speech detected. Try again.")
            block = source.stream.read(source.CHUNK)
            pcm = array("h", block)
            energy = (sum(x*x for x in pcm)/max(1,len(pcm)))**0.5
            if started is None:
                lead.append(block)
                if energy < recognizer.energy_threshold:
                    continue
                started = now
                frames.extend(lead)
            else:
                frames.append(block)
            if energy >= recognizer.energy_threshold:
                last_voice = now
            if now-last_voice > 0.85 or now-started > 12:
                break
        audio = sr.AudioData(b"".join(frames),source.SAMPLE_RATE,source.SAMPLE_WIDTH)
    if cancelled.is_set():
        return ""
    return recognizer.recognize_google(audio, language=lang)


def wait_wake(stop, level):
    import numpy as np
    import pyaudio
    from openwakeword.model import Model
    path = os.getenv("WAKE_MODEL")
    if not path or not Path(path).is_file():
        raise ValueError("Set WAKE_MODEL to a local Hey Jarvis ONNX model, or use push-to-talk.")
    model = Model(wakeword_models=[path], inference_framework="onnx")
    audio = pyaudio.PyAudio()
    try:
        mic = audio.open(rate=16000, channels=1, format=pyaudio.paInt16, input=True, frames_per_buffer=1280)
        try:
            while not stop.is_set():
                samples = np.frombuffer(mic.read(1280, exception_on_overflow=False), dtype=np.int16)
                level(float(np.sqrt(np.mean(samples.astype(float)**2))))
                if max(model.predict(samples).values(), default=0) > 0.55:
                    return True
        finally:
            mic.close()
    finally:
        audio.terminate()
    return False


