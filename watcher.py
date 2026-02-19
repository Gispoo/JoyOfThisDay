import os, sys, time, signal, subprocess
from datetime import datetime, date, timedelta
from urllib import request, parse, error as urlerror

WATCHER_PID_FILE = "watcher_joybot.pid"
BOT_PID_FILE = "joybot.pid"

CHECK_INTERVAL = 10
DAILY_OK_HOUR = 12

# анти-дребезг
RESTART_WINDOW_MINUTES = 10
MAX_CRASHES_IN_WINDOW = 3

LOG_DIR = "logs"
WATCHER_LOG_FILE = os.path.join(LOG_DIR, "watcher_joybot.log")
BOT_PROC_LOG_FILE = os.path.join(LOG_DIR, "joybot.proc.log")
CRASH_TAIL_LINES = 60

ENV_PATH = ".env"


def load_env():
    if not os.path.exists(ENV_PATH):
        return
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs(LOG_DIR, exist_ok=True)
    line = f"{ts} [WATCHER] {msg}\n"
    try:
        with open(WATCHER_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass
    try:
        print(line, end="")
    except Exception:
        pass


def send_tg(text: str):
    token = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or os.getenv("TG_BOT_TOKEN")
    chat_id = os.getenv("ADMIN_CHAT_ID") or os.getenv("OWNER_CHAT_ID") or os.getenv("TG_ADMIN_CHAT_ID")
    if not token or not chat_id:
        log("TG не настроен: нужны BOT_TOKEN и ADMIN_CHAT_ID")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = parse.urlencode({"chat_id": chat_id, "text": text, "disable_notification": False}).encode("utf-8")
    try:
        request.urlopen(request.Request(url, data=data, method="POST"), timeout=10).read()
    except urlerror.URLError as e:
        log(f"TG send error: {e}")


def is_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.restype = wintypes.HANDLE
            h = kernel32.OpenProcess(0x1000, 0, int(pid))
            if h:
                kernel32.CloseHandle(h)
                return True
            return False
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_pid(p):
    try:
        return int(open(p, "r", encoding="utf-8").read().strip())
    except Exception:
        return None


def write_pid(p, pid: int):
    try:
        open(p, "w", encoding="utf-8").write(str(pid))
    except Exception as e:
        log(f"PID write fail {p}: {e}")


def rm(p):
    try:
        os.remove(p)
    except Exception:
        pass


def tail(path: str, n: int) -> str:
    if not os.path.exists(path):
        return "(лог процесса ещё не создан)"
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()[-n:]
        return "".join(lines).strip()
    except Exception as e:
        return f"(не удалось прочитать лог: {e})"


def stop_pid(pid: int):
    try:
        os.kill(pid, signal.SIGTERM)
    except Exception:
        pass


def stop_bot():
    pid = read_pid(BOT_PID_FILE)
    if pid and is_alive(pid):
        log(f"stop bot pid={pid}")
        stop_pid(pid)
        time.sleep(1)
    rm(BOT_PID_FILE)


def start_bot():
    os.makedirs(LOG_DIR, exist_ok=True)
    bot_log = open(BOT_PROC_LOG_FILE, "a", encoding="utf-8", buffering=1)

    # ВАЖНО: запуск как "python -m app.main_bot"
    cmd = [sys.executable, "-u", os.path.join(os.getcwd(), "main.py")]

    kwargs = dict(stdout=bot_log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                  cwd=os.getcwd(), env=os.environ.copy())
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    log(f"LAUNCH: {cmd}")
    p = subprocess.Popen(cmd, **kwargs)
    write_pid(BOT_PID_FILE, p.pid)
    return p


def start_daemon():
    pid = read_pid(WATCHER_PID_FILE)
    if pid and is_alive(pid):
        print(f"watcher already running pid={pid}")
        return
    cmd = [sys.executable, os.path.abspath(__file__), "run"]
    kwargs = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                  cwd=os.getcwd(), env=os.environ.copy())
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000 | 0x00000008 | 0x00000200
    p = subprocess.Popen(cmd, **kwargs)
    write_pid(WATCHER_PID_FILE, p.pid)
    print(f"watcher started pid={p.pid}")


def status():
    w = read_pid(WATCHER_PID_FILE)
    b = read_pid(BOT_PID_FILE)
    print(f"watcher: pid={w}, alive={is_alive(w) if w else False}")
    print(f"bot:     pid={b}, alive={is_alive(b) if b else False}")


def stop_all():
    load_env()
    stop_bot()
    w = read_pid(WATCHER_PID_FILE)
    if w and is_alive(w):
        stop_pid(w)
        time.sleep(1)
    rm(WATCHER_PID_FILE)
    send_tg("⏹ PhotoDupe watcher/бот остановлены (stop)")


def loop():
    load_env()
    send_tg("▶️ PhotoDupe watcher запущен")
    crash_times = []
    crash_today = 0
    last_ok: date | None = None
    blocked = False
    proc = None

    while True:
        now = datetime.now()

        if proc is None and not blocked:
            stop_bot()
            proc = start_bot()
            send_tg("▶️ PhotoDupe бот запущен")

        if proc is not None:
            rc = proc.poll()
            if rc is not None:
                crash_today += 1
                crash_times.append(now)
                ws = now - timedelta(minutes=RESTART_WINDOW_MINUTES)
                crash_times = [t for t in crash_times if t >= ws]

                tlog = tail(BOT_PROC_LOG_FILE, CRASH_TAIL_LINES)
                if len(crash_times) > MAX_CRASHES_IN_WINDOW:
                    blocked = True
                    send_tg(("⚠️ PhotoDupe часто падает — авто-рестарт выключен.\n"
                             f"{len(crash_times)} раз за {RESTART_WINDOW_MINUTES} мин.\n\n"
                             f"Лог:\n{tlog}")[:3800])
                    proc = None
                else:
                    send_tg((f"❌ PhotoDupe упал (код {rc}) — перезапуск.\n"
                             f"Крашов сегодня: {crash_today}\n\n"
                             f"Лог:\n{tlog}")[:3800])
                    stop_bot()
                    proc = start_bot()

        if now.hour >= DAILY_OK_HOUR and (last_ok is None or last_ok != now.date()):
            msg = "⚠️ PhotoDupe: авто-рестарт выключен (частые падения)." if blocked else (
                "✅ PhotoDupe: бот жив, падений за сегодня не было."
                if crash_today == 0 else f"⚠️ PhotoDupe: бот жив, но падал {crash_today} раз(а)."
            )
            send_tg(msg)
            last_ok = now.date()
            crash_today = 0

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("python watcher_photodupe.py start|stop|status|run")
        raise SystemExit(0)
    c = sys.argv[1].lower()
    if c == "start":
        start_daemon()
    elif c == "stop":
        stop_all()
    elif c == "status":
        status()
    elif c == "run":
        loop()
