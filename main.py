import argparse
import sys
from assistant import initialize, answer


def main():
    parser = argparse.ArgumentParser(description="Jarvis AI desktop assistant")
    parser.add_argument("--cli", action="store_true")
    parser.add_argument("--init-db", action="store_true")
    parser.add_argument("--speak", nargs=2, metavar=("RATE", "VOLUME"))
    parser.add_argument("--speech-language", choices=("en","hi"), default="en")
    parser.add_argument("--speech-output")
    args = parser.parse_args()
    if args.speak:
        import pyttsx3
        engine = pyttsx3.init()
        for voice in engine.getProperty("voices"):
            tags = " ".join(x.decode(errors="ignore") if isinstance(x,bytes) else str(x) for x in voice.languages)
            tags = tags.lower().lstrip("".join(map(chr,range(32))))
            if tags.startswith(args.speech_language) or (args.speech_language=="hi" and "hindi" in voice.name.lower()):
                engine.setProperty("voice",voice.id)
                break
        engine.setProperty("rate", int(args.speak[0]))
        engine.setProperty("volume", float(args.speak[1]))
        text = sys.stdin.buffer.read().decode()
        if args.speech_output:
            engine.save_to_file(text,args.speech_output)
        else:
            engine.say(text)
        engine.runAndWait()
        return
    db = initialize()
    if args.init_db:
        print(db.home / "jarvis.sqlite")
    elif args.cli:
        print("JARVIS AI · Type a question or local command. Type /quit to exit.")
        while True:
            try:
                q = input("You > ").strip()
                if q == "/quit":
                    break
                if q:
                    print(answer(db, q, lambda msg: input(msg + " [y/N] ").lower() == "y"))
            except (EOFError, KeyboardInterrupt):
                break
            except Exception as exc:
                print(str(exc))
    else:
        try:
            from desktop import Desktop
        except ImportError as exc:
            missing = getattr(exc, "name", None) or "a desktop dependency"
            raise SystemExit(
                f"The desktop UI needs {missing}. Create a virtual environment and run "
                "python -m pip install -r requirements.txt, or use: python main.py --cli"
            ) from exc
        Desktop(db).mainloop()


if __name__ == "__main__":
    main()
