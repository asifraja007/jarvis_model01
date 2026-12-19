"""Neural speech and cancellable playback. All blocking work lives off the Tk thread."""
import asyncio
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading

ENGLISH = ("en-GB-RyanNeural", "en-GB-SoniaNeural", "en-US-GuyNeural")
HINDI = ("hi-IN-MadhurNeural", "hi-IN-SwaraNeural")


@dataclass(frozen=True)
class Profile:
    english: str
    hindi: str
    rate: int
    pitch: int
    volume: int

    @classmethod
    def load(cls, db):
        def number(key, default, low, high):
            try:
                return max(low, min(high, round(float(db.setting(key, str(default))))))
            except (TypeError, ValueError, OverflowError):
                return default
        english = db.setting("english_voice", ENGLISH[0])
        hindi = db.setting("hindi_voice", HINDI[0])
        try:
            legacy_volume = round(float(db.setting("volume", "0.7")) * 100)
        except (ValueError, OverflowError):
            legacy_volume = 70
        legacy_rate = {"140": -20, "175": -5, "205": 15}.get(db.setting("speed","175"), -5)
        return cls(english if english in ENGLISH else ENGLISH[0], hindi if hindi in HINDI else HINDI[0],
                   number("rate_pct",legacy_rate,-50,50),number("pitch_hz",-8,-40,40),
                   number("volume_pct",legacy_volume,0,100))

    def voice_for(self, text, hint="en-IN"):
        if re.search("[अ-हऀ-ःािीुूेैोौ]", text):
            return self.hindi
        # Romanized Hindi has no script signal. Require multiple common Hindi words.
        words = set(re.findall("[a-z]+",text.lower()))
        markers = words & {"aap","aapka","hai","hain","hoon","kya","kaise","liye","yeh","nahi","nahin","aapko","karna","mein","main","ki","aur","karo","sakta","sakte","chahiye"}
        if len(markers) >= 2 and markers - {"main","ki","mein"}:
            return self.hindi
        return self.hindi if hint == "hi-IN" and markers - {"main","ki","mein"} else self.english


async def generate(path, text, voice, profile):
    import edge_tts
    try:
        message = edge_tts.Communicate(text, voice, rate=f"{profile.rate:+d}%",
                                       pitch=f"{profile.pitch:+d}Hz",volume=f"{profile.volume-100:+d}%")
        await message.save(str(path))
        if not path.stat().st_size:
            raise ConnectionError("Empty speech response")
    except Exception as exc:
        # Only the remote synthesis call falls back. Cancellation bypasses this handler.
        raise ConnectionError("Neural voice service unavailable") from exc


def player_command(path):
    if shutil.which("mpv"):
        return ["mpv","--no-config","--no-video","--really-quiet",str(path)]
    if shutil.which("gst-play-1.0"):
        return ["gst-play-1.0","--no-interactive",str(path)]
    if shutil.which("ffplay"):
        return ["ffplay","-nodisp","-autoexit","-loglevel","error",str(path)]
    raise RuntimeError("Install mpv for neural voice playback (Ubuntu: sudo apt install mpv).")


async def run_audio(command, data=None):
    # Synchronous spawn is on the worker thread. Cancellation cannot lose a just-spawned player.
    proc = subprocess.Popen(command, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=os.name == "posix")
    try:
        if data is not None:
            writer = asyncio.create_task(asyncio.to_thread(proc.communicate, data))
            await writer
        else:
            while proc.poll() is None:
                await asyncio.sleep(0.05)
        if proc.returncode:
            raise RuntimeError("Playback failed. Check the audio device and installed voices.")
    finally:
        if proc.poll() is None:
            try:
                if os.name == "posix":
                    os.killpg(proc.pid,signal.SIGKILL)
                else:
                    proc.kill()
            except ProcessLookupError:
                pass
            proc.wait()


async def speak(text, profile, hint, status):
    voice = profile.voice_for(text,hint)
    if not text.strip() or not profile.volume:
        return
    with tempfile.TemporaryDirectory(prefix="jarvis-voice-") as directory:
        path = Path(directory)/"reply.mp3"
        status("Generating voice…")
        try:
            await asyncio.wait_for(generate(path,text,voice,profile),timeout=35)
        except (ConnectionError, TimeoutError):
            status("Speaking · offline")
            command = [sys.executable]
            if not getattr(sys,"frozen",False):
                command.append(str(Path(__file__).with_name("main.py")))
            command += ["--speak", str(round(175*(1+profile.rate/100))), str(profile.volume/100),
                        "--speech-language",voice[:2],"--speech-output",str(path.with_suffix(".wav"))]
            await run_audio(command,text.encode("utf-8"))
            await run_audio(player_command(path.with_suffix(".wav")))
        else:
            status("Speaking · "+voice.split("-")[-1].removesuffix("Neural"))
            await run_audio(player_command(path))


class SpeechSession:
    """One utterance. Stop gates the microphone until the worker and player have exited."""
    def __init__(self, text, profile, hint):
        self.label = "Preparing voice…"
        self.error = None
        self.cancelled = threading.Event()
        self.finished = threading.Event()
        self.thread = threading.Thread(target=self._run,args=(text,profile,hint),daemon=False)
        self.thread.start()

    def stop(self):
        self.cancelled.set()

    def _status(self, label):
        self.label = label

    async def _watch(self, text, profile, hint):
        job = asyncio.create_task(speak(text,profile,hint,self._status))
        try:
            while not job.done() and not self.cancelled.is_set():
                await asyncio.sleep(0.04)
        finally:
            if self.cancelled.is_set():
                job.cancel()
            try:
                await job
            except asyncio.CancelledError:
                pass

    def _run(self, text, profile, hint):
        try:
            asyncio.run(self._watch(text,profile,hint))
        except Exception as exc:
            self.error = str(exc) or "Voice output failed."
        finally:
            self.finished.set()
