# JARVIS AI

A Windows and Ubuntu desktop assistant for English, Hindi and Hinglish. The laptop runs the interface, local tools, reminders and SQLite database. Gemini or Groq handles AI inference over HTTPS. Use Python 3.11 for the widest optional audio-package compatibility.

## Upgrade an existing Ubuntu installation

Close Jarvis. Extract the voice upgrade archive into the folder containing main.py, accepting replacement of the included source files. The upgrade archive contains only updated application files. Use your existing virtual environment and Gemini configuration.

```bash
cd ~/Documents/JARVIS-AI
sudo apt install mpv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

Open **Settings → Voice**. Click **English preview** and **Hindi preview**, then enable **Speak chat replies**. New profiles use Ryan (British English), Madhur (Hindi), −5% rate, −8 Hz pitch and 70% volume. The sliders persist on release. Previously saved speed and volume choices carry forward. Previews work independently of Gemini and read-aloud settings.

English and Hindi voices can be selected independently. Devanagari selects Hindi, and common Romanized Hindi phrases are recognized heuristically. English responses continue to use the English voice with a Hindi microphone locale. Short Romanized phrases can be ambiguous. For reliable Hindi pronunciation ask Gemini for a response in Devanagari.

Neural synthesis sends spoken text to Microsoft Edge's online speech service using edge-tts. An asynchronous worker writes MP3 audio into a private temporary directory and launches mpv, GStreamer or ffplay. **Stop speech** cancels generation or terminates playback. Push-to-talk and wake detection are blocked until playback ends and a 350 ms speaker tail has elapsed. A connection error or 35-second synthesis timeout switches to local pyttsx3 and an installed system voice. Offline rate and volume are applied; offline pitch and timbre depend on the system engine. The worker removes temporary MP3 and WAV files on completion, cancellation and handled errors. Low power mode slows dashboard animation.

## Windows • first run in VS Code

Extract the ZIP, open the folder containing main.py in VS Code and open a PowerShell terminal there. Install 64-bit Python 3.11 with Tcl/Tk support first. Install mpv or ffplay and add its executable to PATH for speech playback.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Get a Gemini API key from https://aistudio.google.com/apikey and paste it after GEMINI_API_KEY= in .env. Save and close Notepad. Use the model ID available in your provider account. Keep this file private. Then run:

```powershell
.\.venv\Scripts\python.exe main.py
```

## Ubuntu • first run

Use a desktop session with Python 3.11+ and its matching venv, development and Tk packages. On releases with a supported default python3:

```bash
sudo apt update
sudo apt install python3-venv python3-dev python3-tk portaudio19-dev build-essential espeak-ng libespeak1 scrot mpv
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
nano .env
python main.py
```

If Ubuntu supplies libespeak1 through a newer replacement, install the eSpeak runtime available for that release. Chrome, VS Code and calculator commands require those applications installed locally. Screenshot and volume controls depend on desktop permissions. Wayland can limit screenshots and synthesized keypresses.

## First session

1. Type **time** and press Enter to check the local assistant.
2. Ask **Java mein stack aur queue ek example se samjhao** to test the selected cloud provider. A follow-up question uses recent saved chat turns.
3. Try **task Revise Java collections**, **note Focus on BFS**, **create file revision.txt**, **find revision**, **open calculator** or **open https://developer.mozilla.org**. For local commands use the listed English phrases. Other phrasing goes through AI routing and requires internet.
4. In **Settings → General**, enable microphone access. Press **Microphone**, speak after calibration, review the transcript and press Enter to send. Choose hi-IN for Hindi or en-IN for English. Enable **Speak chat replies** in **Settings → Voice** to hear responses. Stop speech interrupts playback. Voice accuracy and pronunciation depend on the language and installed voices. Push-to-talk uses Google's online speech recognition through SpeechRecognition, separate from the chat provider.
5. Select a PDF or UTF-8 TXT in **Document Assistant**. A confirmation names the file and provider before each request. Summaries, notes, MCQs and custom questions use extracted text. Image-only PDFs need OCR first. Documents are processed in chunks, each of which can consume a provider request.
6. **Tasks and Reminders** uses the laptop's local time. The desktop app checks every 15 seconds. Overdue reminders appear the next time the app opens. Open **Conversation History** to search and remove cloud chat turns. **Activity Logs** shows successful desktop actions.
7. Use **search Python documentation on asyncio**, **search Rajkot weather today**, or **search latest technology news** with a Brave Search API key. These return source titles and URLs. Chat has no automatic live data. Ask chat to draft an email or study schedule. Email delivery is outside this release.

## Optional integrations

- **Groq** • Set GROQ_API_KEY in .env and select Groq in Settings. The fallback toggle allows failed Gemini chat requests and their recent conversation context to go to Groq. Document requests always use the selected provider only.
- **Search** • Set BRAVE_SEARCH_API_KEY from https://brave.com/search/api/. Only explicit search queries are sent. Search results are displayed directly.
- **Wake word** • On compatible Python 3.11 systems install openwakeword and onnxruntime in the same venv. Run the following command to download openWakeWord's bundled feature models and wake models, then set WAKE_MODEL to the absolute path of its hey_jarvis ONNX model. Restart Jarvis, enable the microphone and choose **Listen for Hey Jarvis**. Detection runs locally until one activation or Stop. After detection, push-to-talk captures one utterance for transcription. This optional dependency is excluded from the base installation and packaged build by default.

```bash
python -m pip install openwakeword onnxruntime
python -c "from openwakeword.utils import download_models; download_models()"
python -c "import pathlib,openwakeword; print(list(pathlib.Path(openwakeword.__file__).parent.rglob('*jarvis*.onnx')))"
```

## Terminal and database

```bash
python main.py --init-db
python main.py --cli
```

Terminal chat needs only requests and python-dotenv. A text-only setup can install those two packages instead of the full desktop list. Local text commands work without an API key. Type /quit to exit. SQLite tables are created automatically by memory.py. The default data folder is .jarvis-ai in the user's home directory. Set JARVIS_HOME to use another private directory. The files subfolder contains user-created files and screenshots.

## Architecture and data handling

| Module | Responsibility |
| --- | --- |
| main.py | GUI and terminal entry points, database initialization and speech subprocess |
| desktop.py | Ten desktop views, main-thread event queue, preferences, consent prompts and reminder polling |
| assistant.py | Local routing before cloud chat, optional Gemini-to-Groq fallback, bounded conversation context and document prompts |
| cloud.py | Authenticated Gemini and Groq HTTPS chat requests with actionable provider errors |
| actions.py | Local command dispatch, argument validation, confirmed app/browser launches, confined file operations and search |
| voice.py | Microphone capture and optional wake detection |
| speech.py | Bilingual voice profiles, cancellable neural synthesis, playback and offline fallback |
| memory.py | SQLite schema, transactions, history and settings |

The GUI runs blocking provider and audio work on background threads. A model-proposed action always gets a local permission dialog. Desktop launches use an allowlist of executables. File creation uses exclusive creation inside the Jarvis files folder. Chat input and recent turns are sent to the selected provider. Local tool output, activity logs, notes and task lists are excluded from automatic chat context. SQLite stores successful cloud conversations locally in plaintext. Document requests use a separate path with no tools or chat history. API keys stay in environment variables or the local .env file.

## Tests and resource measurements

```bash
python -m unittest discover -v
# Optional pytest runner
python -m pip install pytest
python -m pytest -q
```

When tests live in the included `tests` folder, use this form on Python's
standard-library test runner:

```bash
python -m unittest discover -s tests -v
```

The included suite covers voice profiles and cancellation, SQLite persistence, local command routing, file-path confinement, document validation, and missing-key feedback. Run it in the project virtual environment before packaging. Live Microsoft audio, microphone input, cloud replies and final GUI appearance require an on-device check with the appropriate API key, audio device and desktop session. The desktop memory target and packaged executable should also be checked on the target laptop.

Manual acceptance on the target desktop: send a live AI question and follow-up, deny an app launch, approve a calculator launch, test microphone transcription and Stop speech, open a PDF and decline then approve upload, and restart with an overdue reminder. No real provider key or audio hardware was available for the automated run. The graphical display was inaccessible in the test environment.

## Packaging on the destination OS

From a working desktop venv, run the following on Windows or Ubuntu. Build separately on each OS. Use the entire dist/Jarvis directory.

```bash
python -m pip install pyinstaller
python -m PyInstaller --clean --noconfirm --onedir --name Jarvis --collect-all customtkinter --collect-all speech_recognition --collect-all edge_tts --collect-all pyttsx3 --collect-all pymupdf main.py
```

Copy .env.example beside the resulting executable as .env and fill in the key locally. Launch Jarvis.exe on Windows or ./Jarvis on Ubuntu. The console is retained for troubleshooting and --cli. Source and build instructions are included, with no prebuilt binary.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Add API key / access denied | Check .env next to main.py (or the packaged executable), key permissions and the selected provider. Restart after editing. |
| Model unavailable or rate limited | Choose an accessible model in .env, check quota and billing, or select a configured alternative. |
| Missing tkinter / PyAudio | Install the OS packages above and use the interpreter from the venv. Check microphone OS permissions and default input device. |
| GUI dependencies unavailable | Use the terminal setup and run main.py --cli. |
| Reminders arrive after reopening | Keep the desktop application running for on-time alerts. |
| Unsupported file or blank PDF | Use a text-based PDF or UTF-8 TXT under 20 MB and 120,000 extracted characters. |
| Missing app or tool | Install the local application and ensure its launcher can be found on PATH. Ubuntu terminal uses x-terminal-emulator. |
| No voice output | Try both preview buttons, check volume and verify mpv is on PATH. For offline synthesis check eSpeak and installed languages. |
| Speech recognition network error | Check microphone privacy, internet access and selected language. Typed local commands remain available. |

Provider references: https://ai.google.dev/api/generate-content and https://console.groq.com/docs/openai
