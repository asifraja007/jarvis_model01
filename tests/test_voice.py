import asyncio
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

from memory import Memory
from speech import Profile, SpeechSession, generate, run_audio, speak

DEFAULT = Profile("en-GB-RyanNeural","hi-IN-MadhurNeural",-5,-8,70)


class ProfileTests(unittest.TestCase):
    def test_defaults_and_migration(self):
        with tempfile.TemporaryDirectory() as root:
            db = Memory(root)
            self.assertEqual(Profile.load(db),DEFAULT)
            db.save("volume","0.4")
            db.save("speed","205")
            self.assertEqual(Profile.load(db).volume,40)
            self.assertEqual(Profile.load(db).rate,15)
            db.save("pitch_hz","-200")
            db.save("english_voice","bad")
            self.assertEqual(Profile.load(db).pitch,-40)
            self.assertEqual(Profile.load(db).english,DEFAULT.english)

    def test_languages(self):
        self.assertEqual(DEFAULT.voice_for("आज आप क्या पढ़ेंगे?"),DEFAULT.hindi)
        self.assertEqual(DEFAULT.voice_for("Aap kaise hain?"),DEFAULT.hindi)
        self.assertEqual(DEFAULT.voice_for("Your system is ready.","hi-IN"),DEFAULT.english)

    def test_capture_gate(self):
        try:
            from desktop import Desktop
        except ImportError:
            self.skipTest("Desktop dependencies unavailable")
        ui = Mock(busy=False,speech=object(),mic_resume_at=0)
        ui.db.setting.return_value = "on"
        ui.mic_blocked.side_effect = lambda: Desktop.mic_blocked(ui)
        Desktop.listen(ui)
        Desktop.wake(ui)
        ui.run_job.assert_not_called()
        ui.speech = None
        ui.mic_resume_at = time.monotonic()+2
        self.assertTrue(Desktop.mic_blocked(ui))
        ui.mic_resume_at = 0
        self.assertFalse(Desktop.mic_blocked(ui))


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_edge_arguments(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"voice.mp3"
            async def save(name):
                Path(name).write_bytes(b"fixture")
            client = Mock()
            client.return_value.save = save
            with patch.dict(sys.modules,{"edge_tts":types.SimpleNamespace(Communicate=client)}):
                await generate(path,"Hello",DEFAULT.english,DEFAULT)
            client.assert_called_once_with("Hello",DEFAULT.english,rate="-5%",pitch="-8Hz",volume="-30%")

    async def test_pipeline_reaps_real_player_and_cleans_file(self):
        paths = []
        async def synth(path,*_):
            path.write_bytes(b"fixture")
            paths.append(path)
        def player(path):
            return [sys.executable,"-c","import pathlib,sys; assert pathlib.Path(sys.argv[1]).read_bytes()==b'fixture'",str(path)]
        with patch("speech.generate",synth),patch("speech.player_command",player):
            await speak("नमस्ते",DEFAULT,"en-IN",lambda _:None)
        self.assertFalse(paths[0].parent.exists())

    async def test_offline_command(self):
        with patch("speech.generate",side_effect=ConnectionError),patch("speech.run_audio",new_callable=AsyncMock) as audio, patch("speech.player_command",return_value=["mpv"]):
            await speak("नमस्ते",DEFAULT,"en-IN",lambda _:None)
            cmd, text = audio.await_args_list[0].args
            self.assertEqual(cmd[-7:-2],["--speak","166","0.7","--speech-language","hi"])
            self.assertEqual(text.decode(),"नमस्ते")

    async def test_zero_volume(self):
        profile = Profile(DEFAULT.english,DEFAULT.hindi,-5,-8,0)
        with patch("speech.generate",new_callable=AsyncMock) as synth:
            await speak("Silent",profile,"en-IN",lambda _:None)
            synth.assert_not_awaited()

    async def test_stop_terminates_player(self):
        with tempfile.TemporaryDirectory() as root:
            flag = Path(root)/"pid"
            proc = asyncio.create_task(run_audio([sys.executable,"-c",
                "import os,sys,time,pathlib; pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(10)",str(flag)]))
            for _ in range(100):
                if flag.exists() and flag.stat().st_size:
                    break
                await asyncio.sleep(.01)
            pid = int(flag.read_text())
            proc.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await proc
            if os.name == "posix":
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid,0)

    async def test_player_error_cleanup(self):
        paths = []
        async def synth(path,*_):
            paths.append(path)
        with patch("speech.generate",synth),patch("speech.player_command",side_effect=RuntimeError("Install mpv")):
            with self.assertRaisesRegex(RuntimeError,"mpv"):
                await speak("Hello",DEFAULT,"en-IN",lambda _:None)
        self.assertFalse(paths[0].parent.exists())


class CancellationTests(unittest.TestCase):
    def test_cancel_generation_and_cleanup_without_fallback(self):
        paths = []
        started = threading.Event()
        async def synth(path,*_):
            paths.append(path)
            path.write_bytes(b"partial")
            started.set()
            await asyncio.sleep(20)
        with patch("speech.generate",synth),patch("speech.run_audio",new_callable=AsyncMock) as audio:
            session = SpeechSession("Test",DEFAULT,"en-IN")
            self.assertTrue(started.wait(2))
            session.stop()
            self.assertTrue(session.finished.wait(2))
            audio.assert_not_awaited()
        self.assertFalse(paths[0].parent.exists())
        self.assertIsNone(session.error)
