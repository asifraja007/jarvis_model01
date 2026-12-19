import math
import os
import platform
import queue
import threading
import time
from datetime import datetime
from tkinter import Canvas, filedialog, messagebox, simpledialog
import customtkinter as c
import psutil
from actions import execute
from assistant import answer, ask_document, document_text
from voice import listen, wait_wake
from speech import ENGLISH, HINDI, Profile, SpeechSession

PAGES = ["Dashboard", "AI Chat", "Voice Assistant", "System Monitor", "File Explorer", "Document Assistant",
         "Tasks and Reminders", "Conversation History", "Settings", "Activity Logs"]
ACCENT = "#42d9ea"
ACCENT_DARK = "#126879"
MUTED = ("#627179", "#93a9b5")


class Desktop(c.CTk):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.title("Jarvis AI · Desktop Assistant")
        self.geometry("1120x740")
        self.minsize(820, 580)
        self.events = queue.Queue()
        self.stop_wake = threading.Event()
        self.speech = None
        self.mic_resume_at = 0.0
        self.pending_speech = None
        self.busy = False
        self.state_label = c.StringVar(value="Idle")
        self.conversation = []
        self.doc = None
        self.phase = 0
        self.level = 0
        self.reminding = False
        c.set_appearance_mode(db.setting("theme", "Dark"))
        self.configure(fg_color=("#f1f5f6","#09131d"))
        self.sidebar = c.CTkScrollableFrame(self, width=185, corner_radius=0, fg_color=("#e3eaec","#111d29"))
        self.sidebar.pack(side="left", fill="y")
        c.CTkLabel(self.sidebar, text="JARVIS", text_color=("#115766",ACCENT), font=("Arial", 30, "bold")).pack(pady=(24, 0))
        c.CTkLabel(self.sidebar, text="PERSONAL DESKTOP AI", text_color=MUTED, font=("Arial", 10, "bold")).pack(pady=(0, 18))
        self.nav = {}
        for name in PAGES:
            b = c.CTkButton(self.sidebar, text=name, anchor="w", height=35, corner_radius=7, hover_color=("#c4d7db","#264052"), command=lambda n=name: self.show(n))
            b.pack(fill="x", pady=2)
            self.nav[name] = b
        self.status_chip = c.CTkLabel(self.sidebar, textvariable=self.state_label, corner_radius=10,
                                      fg_color=("#cde8ed", "#173c49"), text_color=("#115766", ACCENT),
                                      padx=12, pady=7)
        self.status_chip.pack(pady=18)
        c.CTkLabel(self.sidebar, text="Local data stays on this device", text_color=MUTED,
                   wraplength=155, justify="center", font=("Arial", 11)).pack(side="bottom", pady=18)
        self.body = c.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=20, pady=16)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.show("Dashboard")
        self.after(70, self.poll)
        self.after(500, self.tick)
        self.after(800, self.reminders)

    def show(self, page):
        self.page = page
        self.low_power = self.db.setting("low power","off") == "on"
        self.core_caption = self.db.setting("provider","Gemini")+"  /  "+self.db.setting("english_voice",ENGLISH[0])
        for w in self.body.winfo_children():
            w.destroy()
        for n, b in self.nav.items():
            b.configure(fg_color="#12576a" if n == page else "transparent", text_color=("gray10","gray90") if n != page else "white")
        header = c.CTkFrame(self.body, fg_color="transparent")
        header.pack(fill="x", pady=(2, 14))
        c.CTkLabel(header, text=page, font=("Arial", 28, "bold")).pack(side="left")
        caption = "Local tools ready" if page != "Settings" else "Preferences save automatically"
        c.CTkLabel(header, text=caption, text_color=MUTED, font=("Arial", 12)).pack(side="right", pady=10)
        if page == "Dashboard":
            self.dashboard_intro()
        if page in {"Dashboard", "Voice Assistant"}:
            self.core = Canvas(self.body, bg="#091724", height=150, highlightthickness=0)
            self.core.pack(fill="x", pady=(4, 10))
        if page in {"Dashboard", "System Monitor"}:
            self.stats = self.box(155)
            self.monitor()
        if page == "Dashboard":
            self.quick_actions()
        if page in {"Dashboard", "AI Chat", "Voice Assistant"}:
            composer = c.CTkFrame(self.body, corner_radius=12, fg_color=("#e3eaec","#142431"))
            composer.pack(side="bottom", fill="x", pady=(8,0))
            self.entry = c.CTkEntry(composer, height=40, border_width=0, placeholder_text="Ask Jarvis in English, Hindi or Hinglish")
            self.entry.pack(side="left", fill="x", expand=True, padx=8, pady=8)
            c.CTkButton(composer, text="Send", width=74, height=38, fg_color=ACCENT_DARK,
                        hover_color="#1d8294", command=self.submit).pack(side="right",padx=8)
            self.entry.bind("<Return>", lambda e: self.submit())
            self.buttons([("Microphone", self.listen), ("Stop speech", self.silence)])
            if page == "Voice Assistant":
                self.buttons([("Listen for Hey Jarvis", self.wake), ("Stop listening", self.stop_listening)])
            self.chatbox = self.box(120, expand=True)
            self.put(self.chatbox, "\n\n".join(self.conversation) or "Try “time”, “open calculator”, or ask a question.")
        elif page == "Settings":
            self.settings_view()
        elif page == "Document Assistant":
            self.buttons([("Choose PDF or TXT", self.pick_doc), ("Summarize", lambda:self.document("Summarize this document.")),
                          ("Study notes", lambda:self.document("Generate study notes.")), ("MCQs", lambda:self.document("Generate practice MCQs with answers."))])
            self.query = c.CTkEntry(self.body, placeholder_text="Ask about the selected document, then press Enter")
            self.query.pack(fill="x")
            self.query.bind("<Return>", lambda e:self.document(self.query.get()))
            self.output = self.box(300, True)
            self.put(self.output, self.doc[0] if self.doc else "Choose a document to begin.")
        elif page == "File Explorer":
            self.buttons([("New file", lambda:self.local_prompt("create file")), ("New folder", lambda:self.local_prompt("create folder")),
                          ("Find", lambda:self.local_prompt("find"))])
            self.output = self.box(300, True)
            folder = self.db.home / "files"
            self.put(self.output, str(folder) + "\n\n" + ("\n".join(sorted(p.name for p in folder.iterdir() if not p.is_symlink())) if folder.is_dir() and not folder.is_symlink() else ""))
        elif page == "Tasks and Reminders":
            self.buttons([("Add task",lambda:self.local_prompt("task")),("Add reminder",self.add_reminder),("Complete",self.complete)])
            self.buttons([("Save note",lambda:self.local_prompt("note")),("Search notes",self.notes)])
            self.output = self.box(300, True)
            self.put(self.output, "\n".join(f"#{i}   {t}   {due or ''}" for i,t,due in self.db.run("SELECT id,title,due FROM tasks WHERE done=0 ORDER BY due IS NULL,due,id")) or "No pending tasks.")
        elif page == "Conversation History":
            self.buttons([("Search",self.history), ("Delete entry",self.delete), ("Clear history",lambda:self.delete(True))])
            self.output = self.box(300, True)
            self.history(False)
        elif page == "Activity Logs":
            self.output = self.box(300, True)
            self.put(self.output, "\n".join(f"{t} UTC   {a}" for t,a in self.db.run("SELECT time,action FROM events ORDER BY id DESC LIMIT 200")) or "No desktop actions yet.")

    def dashboard_intro(self):
        card = c.CTkFrame(self.body, corner_radius=14, fg_color=("#dfeef0", "#102533"))
        card.pack(fill="x", pady=(0, 8))
        for column in range(3):
            card.grid_columnconfigure(column, weight=1)
        profile = Profile.load(self.db)
        values = (
            ("AI PROVIDER", self.db.setting("provider", "Gemini")),
            ("VOICE", profile.english.replace("Neural", "")),
            ("MEMORY", "Private SQLite storage"),
        )
        for column, (title, value) in enumerate(values):
            block = c.CTkFrame(card, fg_color="transparent")
            block.grid(row=0, column=column, sticky="ew", padx=18, pady=13)
            c.CTkLabel(block, text=title, text_color=MUTED, font=("Arial", 10, "bold")).pack(anchor="w")
            c.CTkLabel(block, text=value, font=("Arial", 14, "bold"), wraplength=210, justify="left").pack(anchor="w", pady=(3, 0))

    def quick_actions(self):
        row = c.CTkFrame(self.body, fg_color="transparent")
        row.pack(fill="x", pady=(6, 0))
        c.CTkLabel(row, text="QUICK ACTIONS", text_color=MUTED, font=("Arial", 11, "bold")).pack(side="left", padx=(2, 10))
        for title, command in (("Ask Jarvis", lambda:self.show("AI Chat")),
                               ("Add task", lambda:self.local_prompt("task")),
                               ("Open files", lambda:self.show("File Explorer"))):
            c.CTkButton(row, text=title, width=96, height=28, fg_color="transparent", border_width=1,
                        border_color=("#9fb7bc", "#315264"), command=command).pack(side="left", padx=3)

    def settings_view(self):
        tabs = c.CTkTabview(self.body, anchor="w", fg_color=("#e6edef","#14212e"),
                            segmented_button_selected_color=ACCENT_DARK)
        tabs.pack(fill="both",expand=True)
        voice = c.CTkScrollableFrame(tabs.add("Voice"),fg_color="transparent")
        voice.pack(fill="both",expand=True)
        general = c.CTkScrollableFrame(tabs.add("General"),fg_color="transparent")
        general.pack(fill="both",expand=True)
        profile = Profile.load(self.db)

        def select(parent, label, key, options, default):
            row = c.CTkFrame(parent,fg_color="transparent")
            row.pack(fill="x",padx=12,pady=5)
            c.CTkLabel(row,text=label).pack(side="left")
            menu = c.CTkOptionMenu(row,values=list(options),width=175,command=lambda v:self.preference(key,v))
            menu.set(self.db.setting(key,default) if key not in {"english_voice","hindi_voice"} else default)
            menu.pack(side="right")

        def slider(label,key,value,low,high,suffix):
            row = c.CTkFrame(voice,fg_color="transparent")
            row.pack(fill="x",padx=12,pady=7)
            c.CTkLabel(row,text=label,width=92,anchor="w").pack(side="left")
            display = c.CTkLabel(row,text=f"{value}{suffix}",width=58)
            display.pack(side="right")
            bar = c.CTkSlider(row,from_=low,to=high,number_of_steps=high-low,
                              progress_color="#238194",command=lambda v:display.configure(text=f"{round(v)}{suffix}"))
            bar.set(value)
            bar.pack(side="left",fill="x",expand=True,padx=8)
            bar.bind("<ButtonRelease-1>",lambda _:self.preference(key,str(round(bar.get()))),add="+")

        select(voice,"Speak chat replies","speech",("off","on"),"off")
        select(voice,"English voice","english_voice",ENGLISH,profile.english)
        select(voice,"Hindi voice","hindi_voice",HINDI,profile.hindi)
        slider("Speed","rate_pct",profile.rate,-50,50,"%")
        slider("Pitch","pitch_hz",profile.pitch,-40,40," Hz")
        slider("Volume","volume_pct",profile.volume,0,100,"%")
        c.CTkLabel(voice,text="Spoken reply text uses Microsoft Edge TTS when online. If unavailable, Jarvis tries your installed system voice.",
                   wraplength=440,justify="left").pack(anchor="w",padx=12,pady=8)
        controls = c.CTkFrame(voice,fg_color="transparent")
        controls.pack(fill="x",padx=12,pady=8)
        for label,callback in [("English preview",lambda:self.start_speech("Good evening, Asif. Your workspace is ready.")),
                               ("Hindi preview",lambda:self.start_speech("नमस्ते आसिफ। मैं आपकी सहायता के लिए तैयार हूँ।")),
                               ("Stop speech",self.silence)]:
            c.CTkButton(controls,text=label,width=90,command=callback).pack(side="left",padx=3)
        for label,key,options,default in [
            ("AI provider","provider",("Gemini","Groq"),"Gemini"),("Groq fallback","fallback",("off","on"),"off"),
            ("Microphone access","microphone",("off","on"),"off"),("Recognition language","language",("en-IN","hi-IN"),"en-IN"),
            ("Appearance","theme",("Dark","Light"),"Dark"),("Low power mode","low power",("on","off"),"off")]:
            select(general,label,key,options,default)
        c.CTkLabel(general,text="Push-to-talk sends microphone audio to Google. Chat uses only the provider selected above.",
                   text_color=MUTED, wraplength=440, justify="left").pack(anchor="w",padx=12,pady=10)

    def box(self, height, expand=False):
        box = c.CTkTextbox(self.body, height=height, wrap="word", font=("Arial",15))
        box.pack(fill="both" if expand else "x", expand=expand, pady=4)
        return box

    def put(self, box, text):
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("end", text)
        box.see("end")
        box.configure(state="disabled")

    def buttons(self, items):
        row = c.CTkFrame(self.body, fg_color="transparent")
        row.pack(fill="x", pady=5)
        for title, cmd in items:
            c.CTkButton(row,text=title,width=96,command=cmd).pack(side="left",padx=(0,5))

    def run_job(self, status, work, done):
        if self.busy:
            return
        self.busy = True
        self.state_label.set(status)
        def run():
            try:
                result = work()
                self.events.put(("done", lambda:done(result)))
            except Exception as exc:
                msg = str(exc) or type(exc).__name__
                self.events.put(("done", lambda:messagebox.showerror("Jarvis", msg)))
        threading.Thread(target=run,daemon=True).start()

    def poll(self):
        while not self.events.empty():
            kind, fn = self.events.get()
            if kind == "done":
                self.busy = False
                self.state_label.set("Idle")
            fn()
        if self.speech:
            if self.speech.finished.is_set():
                error = self.speech.error
                cancelled = self.speech.cancelled.is_set()
                self.speech = None
                self.mic_resume_at = time.monotonic()+0.35
                if not self.busy:
                    self.state_label.set("Idle")
                if error and not cancelled:
                    messagebox.showerror("Voice output",error)
                if self.pending_speech is not None:
                    text, self.pending_speech = self.pending_speech, None
                    self.start_speech(text)
            elif not self.busy:
                self.state_label.set("Stopping…" if self.speech.cancelled.is_set() else self.speech.label)
        self.after(80,self.poll)

    def confirm(self, prompt):
        event = threading.Event()
        result = []
        def ask():
            result.append(messagebox.askyesno("Jarvis permission",prompt))
            event.set()
        self.events.put(("ui",ask))
        event.wait()
        return result[0]

    def submit(self, text=None):
        if self.busy:
            return
        text = (text if text is not None else self.entry.get()).strip()
        if not text:
            return
        self.silence()
        self.conversation.append("You   " + text)
        self.show("AI Chat")
        def append(piece):
            if self.page == "AI Chat":
                self.chatbox.configure(state="normal")
                self.chatbox.insert("end",piece)
                self.chatbox.see("end")
                self.chatbox.configure(state="disabled")
        def chunk(piece):
            self.events.put(("ui",lambda:append(piece)))
        append("\n\nJarvis   ")
        self.run_job("Thinking…",lambda:answer(self.db,text,self.confirm,chunk),self.respond)

    def respond(self, text):
        self.conversation.append("Jarvis   " + text)
        self.show("AI Chat")
        if "```" in text:
            blocks = text.split("```")[1::2]
            def copy():
                self.clipboard_clear()
                self.clipboard_append("\n\n".join(b.partition("\n")[2] or b for b in blocks))
            self.buttons([("Copy code", copy)])
        if self.db.setting("speech","off") == "on":
            self.start_speech(text)

    def start_speech(self,text):
        if self.busy:
            return
        if self.speech and not self.speech.finished.is_set():
            self.pending_speech = text
            self.speech.stop()
            return
        self.speech = SpeechSession(text,Profile.load(self.db),self.db.setting("language","en-IN"))
        self.state_label.set("Preparing voice…")

    def silence(self):
        self.pending_speech = None
        if self.speech:
            self.speech.stop()

    def mic_blocked(self):
        return self.speech is not None or time.monotonic() < self.mic_resume_at

    def stop_listening(self):
        self.stop_wake.set()

    def listen(self):
        if self.db.setting("microphone","off") != "on":
            return messagebox.showinfo("Microphone", "Enable microphone access in Settings first.")
        if self.busy or self.mic_blocked():
            return
        self.stop_wake.clear()
        self.run_job("Listening…",lambda:listen(self.db.setting("language","en-IN"),self.stop_wake),self.transcript)

    def transcript(self,text):
        if not self.stop_wake.is_set() and self.db.setting("microphone","off") == "on":
            self.show("AI Chat")
            self.entry.insert(0,text)
            self.entry.focus_set()

    def wake(self):
        if self.db.setting("microphone","off") != "on":
            return self.listen()
        if self.busy or self.mic_blocked():
            return
        self.stop_wake.clear()
        self.run_job("Waiting for Hey Jarvis…",lambda:wait_wake(self.stop_wake,lambda x:setattr(self,"level",x)),lambda hit:self.listen() if hit and not self.stop_wake.is_set() else None)

    def preference(self,key,value):
        self.db.save(key,value)
        if key == "low power":
            self.low_power = value == "on"
        if key == "theme":
            c.set_appearance_mode(value)
            self.show(self.page)
        if key == "speech" and value == "off":
            self.silence()
        if key == "microphone" and value == "off":
            self.stop_listening()

    def monitor(self):
        battery = psutil.sensors_battery() if hasattr(psutil,"sensors_battery") else None
        disk = psutil.disk_usage(str(self.db.home))
        temp = getattr(psutil,"sensors_temperatures",lambda:{})()
        temps = temp.get("coretemp") or temp.get("k10temp") or []
        net = any(x.isup and name.lower() not in ("lo","loopback") and "loopback" not in name.lower() for name,x in psutil.net_if_stats().items())
        self.put(self.stats, f"CPU   {psutil.cpu_percent()}%       RAM   {psutil.virtual_memory().percent}%\n"
                 f"Disk free   {disk.free/2**30:.1f} GB       Battery   {str(round(battery.percent))+'%' if battery else 'N/A'}\n"
                 f"Network interface   {'Up' if net else 'Down'}       Uptime   {(time.time()-psutil.boot_time())/3600:.1f} h\n"
                 f"{platform.system()} {platform.release()}       CPU temperature   {str(temps[0].current)+' °C' if temps else 'N/A'}")

    def tick(self):
        low = self.low_power
        self.phase += 1
        if self.page in {"Dashboard","Voice Assistant"}:
            cv = self.core
            cv.delete("all")
            width = cv.winfo_width()
            x = width//2 if width < 460 else 78
            if width >= 460:
                cv.create_text(162,54,text=self.state_label.get(),anchor="w",fill="#ecf7fa",font=("Arial",21,"bold"))
                cv.create_text(163,87,text=self.core_caption,
                               anchor="w",fill="#92adb9",font=("Arial",12))
            for r in [47,39,24]:
                cv.create_oval(x-r,70-r,x+r,70+r,outline=ACCENT if r==39 else "#226784",width=2)
            cv.create_arc(x-54,16,x+54,124,start=(self.phase*5)%360,extent=95,outline=ACCENT,width=3,style="arc")
            cv.create_text(x,70,text="J",fill=ACCENT,font=("Arial",24,"bold"))
            if self.state_label.get().startswith("Waiting"):
                amp = min(15,self.level/120)
                for i in range(17):
                    h = 1+abs(math.sin(i*.8+self.phase))*amp
                    cv.create_line(x-48+i*6,138-h,x-48+i*6,138+h,fill=ACCENT)
        if self.page in {"Dashboard","System Monitor"} and (low or self.phase%12==0):
            self.monitor()
        self.after(3000 if low else 250,self.tick)

    def pick_doc(self):
        p = filedialog.askopenfilename(filetypes=[("Documents","*.txt *.pdf")])
        if p:
            def loaded(text):
                self.doc = (p,text)
                self.show("Document Assistant")
            self.run_job("Reading…",lambda:document_text(p),loaded)

    def document(self, question):
        if not self.doc or not question.strip() or self.busy:
            return
        provider = self.db.setting("provider","Gemini")
        p, text = self.doc
        if messagebox.askyesno("Share document?",f"Send the text of {p} and your question to {provider}?"):
            def done(value):
                self.show("Document Assistant")
                self.put(self.output,value)
            self.run_job("Reading document…",lambda:ask_document(provider,p,text,question),done)

    def local_prompt(self,command):
        value = simpledialog.askstring(command,"Enter text or name")
        if value:
            try:
                action = {"create file":"file", "create folder":"folder"}.get(command,command)
                result = execute(("desktop_action", {"action":action,"value":value}),self.db,lambda _:True)
                self.show(self.page)
                messagebox.showinfo("Jarvis",result)
            except Exception as exc:
                messagebox.showerror("Jarvis",str(exc))

    def add_reminder(self):
        title = simpledialog.askstring("Reminder","What should Jarvis remind you about?")
        if not title:
            return
        due = simpledialog.askstring("Local time","Enter YYYY-MM-DD HH:MM")
        if due:
            try:
                stamp = datetime.strptime(due,"%Y-%m-%d %H:%M")
            except ValueError:
                return messagebox.showerror("Reminder","Use YYYY-MM-DD HH:MM.")
            self.db.run("INSERT INTO tasks(title,due) VALUES(?,?)",title,stamp.isoformat(timespec="minutes"))
            self.show(self.page)

    def reminders(self):
        for i,title in self.db.due(datetime.now().isoformat(timespec="minutes")):
            messagebox.showinfo("Jarvis reminder",title)
            self.db.run("UPDATE tasks SET notified=1 WHERE id=?",i)
        self.after(15000,self.reminders)

    def complete(self):
        i = simpledialog.askinteger("Complete task","Task number")
        if i:
            self.db.run("UPDATE tasks SET done=1 WHERE id=?",i)
            self.show(self.page)

    def notes(self):
        q = simpledialog.askstring("Search notes","Search text (blank for all)")
        if q is not None:
            rows = self.db.run("SELECT body FROM notes WHERE instr(lower(body),lower(?)) ORDER BY id DESC LIMIT 100",q)
            self.put(self.output,"\n\n".join(r[0] for r in rows) or "No notes found.")

    def history(self, ask=True):
        q = simpledialog.askstring("Search history","Search text") if ask else ""
        if q is not None:
            self.put(self.output,"\n\n".join(f"#{i}   {a}\n{b}" for i,a,b in self.db.history(q)) or "No saved conversations.")

    def delete(self, all_rows=False):
        i = None if all_rows else simpledialog.askinteger("Delete entry","Entry number")
        if (all_rows or i) and messagebox.askyesno("Confirm deletion","Permanently delete the selected history?"):
            if all_rows:
                self.db.run("DELETE FROM chat")
            else:
                self.db.run("DELETE FROM chat WHERE id=?",i)
            self.conversation.clear()
            self.history(False)

    def close(self):
        self.stop_listening()
        self.silence()
        try:
            self.db.close()
        except Exception:
            pass
        self.destroy()
