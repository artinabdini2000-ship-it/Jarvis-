# jarvis.py  -  Persian voice agent for Windows
#
# Setup (once, in CMD):
#   pip install openai faster-whisper SpeechRecognition pyaudio pyautogui pyperclip edge-tts pygame
#   Get a free key at https://aistudio.google.com/apikey then:
#   setx JARVIS_API_KEY "your-key"      (close and reopen the terminal / VS Code after this)
# Run:
#   python jarvis.py          -> voice mode, say: "جارویس مرورگر رو ببند"
#   python jarvis.py --text   -> type commands instead (good for testing)
# Other brains: set JARVIS_BASE_URL / JARVIS_MODEL (OpenAI, or Ollama: http://localhost:11434/v1)

import os, sys, json, asyncio, tempfile, subprocess, webbrowser, time
import pyautogui, pyperclip, pygame, edge_tts

os.system("chcp 65001 >nul")
try:
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass
from openai import OpenAI

TEXT_MODE = "--text" in sys.argv
WAKE = ["جارویس", "جاروس", "جاویس", "جارویز", "جاروویس", "جارو", "چارویس", "jarvis", "jarwis"]
VOICE = "fa-IR-FaridNeural"

API_KEY = os.environ.get("JARVIS_API_KEY")
if not API_KEY:
    print("JARVIS_API_KEY is not set. Run:  setx JARVIS_API_KEY \"your-key\"  then reopen the terminal.")
    input("Press Enter to exit...")
    sys.exit(1)

client = OpenAI(
    api_key=API_KEY,
    base_url=os.environ.get("JARVIS_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"),
)
MODEL = os.environ.get("JARVIS_MODEL", "gemini-3.5-flash-lite")

# ---------------- voice out ----------------
pygame.mixer.init()


def speak(text):
    log("jarvis:", text)
    f = os.path.join(tempfile.gettempdir(), f"jarvis_{time.time_ns()}.mp3")
    try:
        asyncio.run(edge_tts.Communicate(text, VOICE).save(f))
        pygame.mixer.music.load(f)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            time.sleep(0.1)
        pygame.mixer.music.unload()
    except Exception as e:
        print("(TTS error)", e)


# ---------------- tools ----------------
def ps(cmd):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                       capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=60)
    return (r.stdout + r.stderr).strip()[:3000] or "done"


def list_open_windows():
    return ps("Get-Process | Where-Object {$_.MainWindowTitle} | "
              "Select-Object ProcessName, MainWindowTitle | Format-Table -HideTableHeaders")


def close_app(process_name):
    name = process_name.replace(".exe", "")
    return ps(f"Stop-Process -Name '{name}' -ErrorAction SilentlyContinue; 'closed {name}'")


def close_active_window():
    pyautogui.hotkey("alt", "f4")
    return "closed active window"


def open_app(name):
    subprocess.Popen(f'start "" "{name}"', shell=True)
    return f"opened {name}"


def open_url(url):
    webbrowser.open(url)
    return f"opened {url}"


def press_keys(keys):
    pyautogui.hotkey(*keys)
    return f"pressed {'+'.join(keys)}"


def type_text(text):
    pyperclip.copy(text)
    pyautogui.hotkey("ctrl", "v")
    return "typed"


def run_powershell(command):
    print(f"\n⚠️  جارویس می‌خواد اجرا کنه:\n{command}")
    if input("اجازه می‌دی؟ (y/n): ").strip().lower() != "y":
        return "user refused"
    return ps(command)


TOOLS_IMPL = {f.__name__: f for f in [list_open_windows, close_app, close_active_window, open_app,
                                      open_url, press_keys, type_text, run_powershell]}


def tool(name, desc, props=None, req=None):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props or {}, "required": req or []}}}


TOOLS = [
    tool("list_open_windows", "List open windows with their process names. Use before closing something."),
    tool("close_app", "Close all windows of an app by process name (chrome, msedge, firefox, notepad, spotify...).",
         {"process_name": {"type": "string"}}, ["process_name"]),
    tool("close_active_window", "Close the window currently in front (Alt+F4)."),
    tool("open_app", "Open an app or file, e.g. chrome, notepad, calc, explorer, spotify, ms-settings:.",
         {"name": {"type": "string"}}, ["name"]),
    tool("open_url", "Open a website or a Google/YouTube search URL in the default browser.",
         {"url": {"type": "string"}}, ["url"]),
    tool("press_keys", "Press a keyboard shortcut, e.g. ['ctrl','t'], ['win','d'], ['volumeup'], ['volumemute'], ['playpause'].",
         {"keys": {"type": "array", "items": {"type": "string"}}}, ["keys"]),
    tool("type_text", "Type text (Persian or English) into the focused field.",
         {"text": {"type": "string"}}, ["text"]),
    tool("run_powershell", "Run any PowerShell command for tasks other tools can't do (files, settings, shutdown, info). The user confirms first.",
         {"command": {"type": "string"}}, ["command"]),
]

SYSTEM = ("تو جارویسی، دستیار صوتی روی لپ‌تاپ ویندوزی. دستورهای فارسی رو با ابزارها انجام بده. "
          "اگه مطمئن نیستی چی بازه، اول list_open_windows. بعد از کار، خیلی کوتاه (یک جمله) و مودبانه به فارسی بگو چیکار کردی. "
          "هیچوقت بدون درخواست فایلی پاک نکن.")
history = [{"role": "system", "content": SYSTEM}]


def agent(command):
    history.append({"role": "user", "content": command})
    for _ in range(8):
        msg = client.chat.completions.create(model=MODEL, messages=history, tools=TOOLS).choices[0].message
        history.append(msg.model_dump(exclude_none=True))
        if not msg.tool_calls:
            return msg.content or "انجام شد."
        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments or "{}")
            log("tool:", tc.function.name, args)
            try:
                out = TOOLS_IMPL[tc.function.name](**args)
            except Exception as e:
                out = f"error: {e}"
            history.append({"role": "tool", "tool_call_id": tc.id, "content": str(out)})
    return "نتونستم کامل انجامش بدم."


# ---------------- voice in ----------------
import difflib
NO_WAKE = os.environ.get("JARVIS_WAKE", "on").lower() == "off" or "--nowake" in sys.argv
LOG = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "jarvis_log.txt")


def log(*a):
    line = " ".join(str(x) for x in a)
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def norm(t):
    return (t.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
             .replace("ـ", "").lower())


def strip_wake(text):
    t = norm(text.strip())
    if NO_WAKE:
        return t.strip(" ،,.!؟?")
    words = t.split()
    for i, w in enumerate(words[:4]):
        w2 = w.strip(" ،,.!؟?")
        if any(k in w2 for k in WAKE) or max(difflib.SequenceMatcher(None, w2, k).ratio() for k in WAKE) >= 0.6:
            return " ".join(words[i + 1:]).strip(" ،,.!؟?")
    return None


def self_test():
    print("Model:", MODEL, "| Base:", client.base_url)
    try:
        r = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": "say ok"}])
        print("Brain OK:", (r.choices[0].message.content or "").strip()[:40])
        return True
    except Exception as e:
        print("\n*** Brain ERROR ***\n", repr(e))
        print("Check JARVIS_API_KEY (new key at aistudio.google.com/apikey) or set JARVIS_MODEL.")
        speak("کلید یا مدل هوش مصنوعی کار نمی‌کنه. متن خطا رو توی پنجره ببین.")
        return False


def main():
    self_test()
    if TEXT_MODE:
        while True:
            cmd = input("\nشما: ")
            if cmd.strip():
                try:
                    speak(agent(cmd))
                except Exception as e:
                    print("error:", repr(e))

    import speech_recognition as sr
    from faster_whisper import WhisperModel
    print("Loading speech model (first run downloads ~460 MB)...")
    stt = WhisperModel("small", device="cpu", compute_type="int8")
    r = sr.Recognizer()
    r.pause_threshold = 0.8
    wav = os.path.join(tempfile.gettempdir(), "jarvis_in.wav")

    def hear(src):
        audio = r.listen(src, phrase_time_limit=10)
        with open(wav, "wb") as fh:
            fh.write(audio.get_wav_data())
        segs, _ = stt.transcribe(wav, language="fa", vad_filter=True, initial_prompt="جارویس، مرورگر رو ببند. جارویس، کروم رو باز کن.")
        return "".join(s.text for s in segs).strip()

    with sr.Microphone() as src:
        r.adjust_for_ambient_noise(src, duration=1)
        log("Mic ready. Wake word:", "OFF" if NO_WAKE else "ON", "| log file:", LOG)
        speak("جارویس آماده‌ست.")
        while True:
            try:
                text = hear(src)
                if not text:
                    continue
                log("heard:", text)
                cmd = strip_wake(text)
                if cmd is None:
                    log("  (no wake word - say Jarvis first)")
                    continue
                if not cmd:
                    speak("بله؟")
                    cmd = hear(src)
                    log("heard:", cmd)
                if cmd:
                    speak(agent(cmd))
            except KeyboardInterrupt:
                break
            except Exception as e:
                log("error:", repr(e))
                speak("یه مشکلی پیش اومد، متنش رو توی پنجره ببین.")


if __name__ == "__main__":
    main()
