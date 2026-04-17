import subprocess
import threading
import requests
import pyttsx3
import speech_recognition as sr
import random
import sys
import webbrowser
import urllib.parse
from queue import Queue

# ================= CONFIG =================
ASSISTANT_NAME = "Aksh"
OLLAMA_URL = "http://localhost:11434/api/generate"
MIC_DEVICE_INDEX = None  # set to an int (0,1,2...) if default mic keeps failing

SYSTEM_PROMPT = (
    "Tu Aksh hai. Hinglish me baat kar. "
    "Human jaisa, thoda frank, bhai tone. "
    "Short aur clear jawab."
)

FILLERS = ["hmm", "acha", "haan bhai", "samajh gaya"]

# ================= VOICE =================
_tts_queue: "Queue[str | None]" = Queue()

try:
    engine = pyttsx3.init()
    engine.setProperty("rate", 165)
except Exception as e:
    engine = None
    print(f"[TTS] init failed ({e}). Voice output disabled; text only.")

def _tts_worker():
    # pyttsx3 is not thread-safe; keep all TTS in one dedicated thread.
    while True:
        text = _tts_queue.get()
        if text is None:
            return
        if engine is None:
            continue
        try:
            engine.say(text)
            engine.runAndWait()
        except Exception as e:
            print(f"[TTS] speak failed ({e}). Continuing text-only.")

def speak(text):
    print(f"\n[AKSH]: {text}")
    _tts_queue.put(text)

# ================= MIC =================
def listen():
    r = sr.Recognizer()
    try:
        mic = sr.Microphone(device_index=MIC_DEVICE_INDEX)
    except Exception as e:
        print(f"\n[MIC] Not available ({e}). Falling back to typing.")
        try:
            names = sr.Microphone.list_microphone_names()
            if names:
                print("\n[MIC] Available input devices:")
                for i, name in enumerate(names):
                    print(f"  - {i}: {name}")
                print("\n[MIC] Tip: set MIC_DEVICE_INDEX in aksh.py to one of the above numbers.")
        except Exception as e2:
            print(f"[MIC] Could not list devices ({e2}).")
        return ""

    with mic as source:
        print("\n[MIC] Bol (4 sec)...")
        r.adjust_for_ambient_noise(source)
        try:
            audio = r.listen(source, timeout=4, phrase_time_limit=5)
        except Exception:
            return ""
    try:
        text = r.recognize_google(audio, language="en-IN")
        print("[YOU]:", text)
        return text
    except Exception:
        return ""

def get_input():
    voice = listen()
    if voice:
        return voice
    return input("\n[TYPE]: ")

# ================= FAST OLLAMA =================
def ask_ollama(prompt, callback):
    try:
        print("[OLLAMA] thinking...")
        r = requests.post(
            OLLAMA_URL,
            json={
                "model": "llama3",
                "prompt": SYSTEM_PROMPT + "\nUser: " + prompt + "\nAksh:",
                "stream": False
            },
            timeout=20
        )
        ans = r.json().get("response", "")
        callback(ans.strip())
    except Exception as e:
        print(f"[OLLAMA] error: {e}")
        callback("Ollama run nahi ho raha ya network issue hai bhai.")

# ================= APP OPEN =================
def open_app(cmd):
    apps = {
        "notepad": "notepad",
        "calculator": "calc",
        "chrome": "start chrome",
        "cmd": "start cmd",
        "whatsapp": "start whatsapp:"
    }
    for k in apps:
        if k in cmd:
            print(f"[ACTION] Opening app: {k} -> {apps[k]}")
            subprocess.Popen(apps[k], shell=True)
            return f"{k} khol diya bhai."
    return None

def open_web(cmd: str):
    pages = {
        "youtube": "https://www.youtube.com/",
        "yt": "https://www.youtube.com/",
        "google": "https://www.google.com/",
        "gmail": "https://mail.google.com/",
        "instagram": "https://www.instagram.com/",
        "spotify": "https://open.spotify.com/",
    }
    for k, url in pages.items():
        if k in cmd:
            print(f"[ACTION] Opening website: {k} -> {url}")
            webbrowser.open(url)
            return f"{k} khol diya bhai."
    return None

def whatsapp_prefill(message: str, phone: str | None = None):
    # Opens WhatsApp Web compose with prefilled text (does not auto-send).
    text = urllib.parse.quote(message or "")
    if phone:
        phone_digits = "".join(ch for ch in phone if ch.isdigit())
        url = f"https://wa.me/{phone_digits}?text={text}"
    else:
        url = f"https://web.whatsapp.com/send?text={text}"
    print(f"[ACTION] Opening WhatsApp compose: {url}")
    webbrowser.open(url)

def try_send_whatsapp(message: str, phone: str | None = None):
    """
    Best-effort:
    - If `pywhatkit` is installed and a phone number is provided, send instantly.
    - Otherwise, open WhatsApp Web with a prefilled message (manual send).
    """
    if not message:
        return "Message empty hai bhai."

    if phone:
        try:
            import pywhatkit  # type: ignore

            phone_clean = phone.strip()
            if not phone_clean.startswith("+"):
                phone_clean = "+" + phone_clean.lstrip("+")
            print(f"[ACTION] Sending WhatsApp instantly via pywhatkit -> {phone_clean}")
            pywhatkit.sendwhatmsg_instantly(phone_clean, message, wait_time=12, tab_close=False)
            return "WhatsApp pe message bhej diya bhai."
        except Exception as e:
            print(f"[WARN] pywhatkit send failed ({e}). Falling back to prefill.")
            whatsapp_prefill(message, phone=phone)
            return "WhatsApp open kar diya bhai, message ready hai (send kar de)."

    whatsapp_prefill(message)
    return "WhatsApp open kar diya bhai, message ready hai (send kar de)."

# ================= MAIN BRAIN =================
def handle(cmd):
    c = cmd.lower()

    if c in ["bye", "exit", "quit"]:
        speak("Bye bhai, phir milte hain.")
        sys.exit()

    if c.startswith("open"):
        res = open_web(c) or open_app(c)
        if res:
            speak(res)
            return

    if ("msg to" in c) or ("message to" in c) or (c.startswith("send message")):
        # Examples:
        # - "msg to rahul hi bro"
        # - "message to +9198xxxxxxx hey"
        # - "send message to +9198xxxxxxx hi"
        target = None
        message = cmd
        for key in ["msg to", "message to", "send message to"]:
            if key in c:
                before, after = cmd.split(key, 1)
                after = after.strip()
                parts = after.split(" ", 1)
                target = parts[0].strip() if parts else None
                message = parts[1].strip() if len(parts) > 1 else ""
                break

        print(f"[ACTION] WhatsApp request target={target!r} message={message!r}")
        reply = try_send_whatsapp(message=message, phone=target if (target and any(ch.isdigit() for ch in target)) else None)
        speak(reply)
        return

    # instant human filler
    speak(random.choice(FILLERS))

    def final_reply(ans):
        if ans:
            speak(ans)
        else:
            speak("Samajh nahi aaya bhai.")

    threading.Thread(
        target=ask_ollama,
        args=(cmd, final_reply),
        daemon=True
    ).start()

# ================= START =================
threading.Thread(target=_tts_worker, daemon=True).start()
speak("Yo bhai! Main Aksh hoon. Ready hoon.")

while True:
    user = get_input()
    if user:
        handle(user)
