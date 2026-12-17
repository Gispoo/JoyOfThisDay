import os, sys, time, signal, subprocess
from datetime import datetime
import requests

# watcher.py живёт в scripts/, но все относительные пути (env, logs, run, data)
# должны считаться от корня проекта — иначе поведение будет зависеть от того,
# из какой директории его запустили (systemd/nssm/руками).
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(BASE_DIR)

RUN_DIR = "run"
WATCHER_PID_FILE = os.path.join(RUN_DIR, "watcher_joybot.pid")
BOT_PID_FILE = os.path.join(RUN_DIR, "joybot.pid")

CHECK_INTERVAL = 10

# авто-перезапуск упавшего бота: не больше MAX_AUTO_RESTARTS раз подряд и не чаще раза
# в RESTART_MIN_INTERVAL_MINUTES (считая от прошлого запуска). Если бот перед падением
# проработал STABLE_RUN_MINUTES, счётчик обнуляется: это новый сбой, а не crash-loop.
RESTART_MIN_INTERVAL_MINUTES = 10
MAX_AUTO_RESTARTS = 2
STABLE_RUN_MINUTES = 60

LOG_DIR = "logs"
WATCHER_LOG_FILE = os.path.join(LOG_DIR, "watcher_joybot.log")
BOT_PROC_LOG_FILE = os.path.join(LOG_DIR, "joybot.proc.log")
CRASH_TAIL_LINES = 60

ENV_PATH = ".env"

UNHEALTHY_PATTERNS = (
    "CERTIFICATE_VERIFY_FAILED",
    "Failed to fetch updates",
    "TelegramNetworkError",
    "TelegramConflictError",
    "Cannot reach Telegram",
)

UNHEALTHY_ALERT_COOLDOWN_MINUTES = 30

MAX_LOG_BYTES = 5 * 1024 * 1024
LOG_BACKUPS = 3

ROTATED_LOG_FILES = (
    WATCHER_LOG_FILE,
    BOT_PROC_LOG_FILE,
)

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
    rotate_log_file(WATCHER_LOG_FILE)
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

# Тот же Cloudflare Worker, что и в main.py/app/config/settings.py — нужен, чтобы
# сообщения от watcher'а тоже доходили из России, где api.telegram.org заблокирован.
DEFAULT_CF_WORKER_URL = "https://broad-flower-22fb.ogilko-019283.workers.dev"


def send_tg(text: str):
    token = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or os.getenv("TG_BOT_TOKEN")
    chat_id = os.getenv("ADMIN_CHAT_ID") or os.getenv("OWNER_CHAT_ID") or os.getenv("TG_ADMIN_CHAT_ID")
    cf_proxy_url = os.getenv("CF_PROXY_URL") or os.getenv("CF_WORKER_URL") or DEFAULT_CF_WORKER_URL

    if not token or not chat_id:
        log("TG не настроен: нужны BOT_TOKEN и ADMIN_CHAT_ID")
        return

    # Запрос всегда идёт через Cloudflare Worker, убирая лишние слэши на конце
    base_url = cf_proxy_url.strip().rstrip('/')
    url = f"{base_url}/bot{token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": text,
        "disable_notification": False,
    }

    try:
        # Прокси в параметрах больше не нужны, запрос идет по обычному HTTPS напрямую к Cloudflare
        resp = requests.post(url, data=payload, timeout=15)
        resp.raise_for_status()

        data = resp.json()
        if not data.get("ok"):
            log(f"TG API error: {data}")
    except requests.RequestException as e:
        err = str(e)
        if token:
            err = err.replace(token, "<TOKEN>")
        log(f"TG send error via Cloudflare Worker: {err}")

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

def ensure_project_venv():
    venv_python = os.path.join("Scripts", "python.exe") if os.name == "nt" else os.path.join("bin", "python")
    expected = os.path.normcase(os.path.abspath(os.path.join(os.getcwd(), ".venv", venv_python)))
    actual = os.path.normcase(os.path.abspath(sys.executable))

    if actual != expected:
        log(f"wrong python executable: {sys.executable}; expected {expected}; exiting")
        raise SystemExit(2)


def ensure_single_watcher():
    current = os.getpid()
    old = read_live_pid(WATCHER_PID_FILE)

    if old and old != current:
        log(f"another watcher already running pid={old}; exiting")
        raise SystemExit(0)

    write_pid(WATCHER_PID_FILE, current)


def read_pid(p):
    try:
        return int(open(p, "r", encoding="utf-8").read().strip())
    except Exception:
        return None

def boot_time() -> float:
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
            return time.time() - ctypes.windll.kernel32.GetTickCount64() / 1000
        return time.time() - float(open("/proc/uptime").read().split()[0])
    except Exception:
        return 0.0


def read_live_pid(p):
    """pid из файла, только если файл записан после загрузки системы и процесс жив.
    После перезагрузки старый номер достаётся чужому процессу: 16.12.2026 сервер упал,
    pid бота занял svchost, вотчер решил «бот уже запущен» и не поднял его."""
    pid = read_pid(p)
    try:
        if os.path.getmtime(p) < boot_time():
            return None
    except OSError:
        return None
    return pid if is_alive(pid) else None


def write_pid(p, pid: int):
    try:
        os.makedirs(RUN_DIR, exist_ok=True)
        open(p, "w", encoding="utf-8").write(str(pid))
    except Exception as e:
        log(f"PID write fail {p}: {e}")


def rm(p):
    try:
        os.remove(p)
    except Exception:
        pass

def rotate_log_file(path: str, max_bytes: int = MAX_LOG_BYTES, backups: int = LOG_BACKUPS):
    try:
        if not os.path.exists(path):
            return

        if os.path.getsize(path) < max_bytes:
            return

        for i in range(backups - 1, 0, -1):
            src = f"{path}.{i}"
            dst = f"{path}.{i + 1}"
            if os.path.exists(dst):
                os.remove(dst)
            if os.path.exists(src):
                os.rename(src, dst)

        first = f"{path}.1"
        if os.path.exists(first):
            os.remove(first)

        os.rename(path, first)

        # создаём пустой файл на месте старого
        open(path, "w", encoding="utf-8").close()
    except Exception as e:
        try:
            print(f"log rotate failed for {path}: {e}")
        except Exception:
            pass


def rotate_logs():
    os.makedirs(LOG_DIR, exist_ok=True)
    for path in ROTATED_LOG_FILES:
        rotate_log_file(path)

def tail(path: str, n: int) -> str:
    if not os.path.exists(path):
        return "(лог процесса ещё не создан)"
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()[-n:]
        return "".join(lines).strip()
    except Exception as e:
        return f"(не удалось прочитать лог: {e})"

def file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def read_since(path: str, pos: int) -> tuple[str, int]:
    try:
        if not os.path.exists(path):
            return "", pos

        size = os.path.getsize(path)
        if size < pos:
            pos = 0

        with open(path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(pos)
            data = f.read()
            return data, f.tell()
    except Exception:
        return "", pos


def summarize_error_text(text: str) -> str | None:
    if not text:
        return None

    patterns = (
        ("CERTIFICATE_VERIFY_FAILED", "ошибка SSL-сертификата"),
        ("self-signed certificate", "самоподписанный SSL-сертификат в цепочке"),
        ("TelegramConflictError", "запущен другой экземпляр бота"),
        ("TelegramNetworkError", "сетевая ошибка Telegram API"),
        ("Failed to fetch updates", "polling не может получить updates"),
        ("Cannot reach Telegram", "бот не смог подключиться к Telegram API"),
        ("ModuleNotFoundError", "не хватает Python-зависимости"),
        ("Traceback", "исключение в Python"),
    )

    for needle, reason in patterns:
        if needle in text:
            return reason

    return None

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
    rotate_log_file(BOT_PROC_LOG_FILE)
    bot_log = open(BOT_PROC_LOG_FILE, "a", encoding="utf-8", buffering=1)

    cmd = [sys.executable, "-u", "-m", "app.main"]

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
    send_tg("⏹ JoyOfThisDay watcher/бот остановлены (stop)")

def loop():
    load_env()
    ensure_project_venv()
    ensure_single_watcher()

    proc = None
    bot_pid = None
    bot_failed = False
    health_alert_sent = False
    restarts = 0  # авто-перезапусков подряд
    restart_at = None  # когда перезапустить упавшего бота
    launched_at = time.time()

    old_pid = read_live_pid(BOT_PID_FILE)

    if old_pid:
        bot_pid = old_pid
        log(f"bot already running pid={bot_pid}; keep it")
        bot_status = "бот уже был запущен"
    else:
        rm(BOT_PID_FILE)
        proc = start_bot()
        bot_pid = proc.pid
        bot_status = "бот запущен"

    send_tg(f"▶️ JoyOfThisDay: watcher запущен, {bot_status}")

    bot_log_pos = file_size(BOT_PROC_LOG_FILE)

    while True:
        rotate_logs()

        new_log, bot_log_pos = read_since(BOT_PROC_LOG_FILE, bot_log_pos)

        if restart_at is not None:
            if time.time() >= restart_at:
                rm(BOT_PID_FILE)
                proc = start_bot()
                bot_pid = proc.pid
                launched_at = time.time()
                restart_at = None
                health_alert_sent = False
                send_tg(f"🔄 JoyOfThisDay: бот перезапущен ({restarts} из {MAX_AUTO_RESTARTS})")

        elif not bot_failed:
            rc = None
            exited = False

            if proc is not None:
                rc = proc.poll()
                exited = rc is not None
            elif bot_pid:
                exited = not is_alive(bot_pid)

            if exited:
                full_tail = tail(BOT_PROC_LOG_FILE, CRASH_TAIL_LINES)
                reason = summarize_error_text(new_log) or summarize_error_text(full_tail) or "процесс завершился"
                rm(BOT_PID_FILE)
                code_text = str(rc) if rc is not None else "неизвестно"

                if time.time() - launched_at >= STABLE_RUN_MINUTES * 60:
                    restarts = 0

                if restarts < MAX_AUTO_RESTARTS:
                    restarts += 1
                    restart_at = max(time.time(), launched_at + RESTART_MIN_INTERVAL_MINUTES * 60)
                    when = datetime.fromtimestamp(restart_at).strftime("%H:%M")
                    log(f"bot stopped rc={rc}; reason={reason}; restart {restarts}/{MAX_AUTO_RESTARTS} at {when}")
                    plan = f"Перезапущу в {when} (попытка {restarts} из {MAX_AUTO_RESTARTS})."
                else:
                    bot_failed = True
                    log(f"bot stopped rc={rc}; reason={reason}; no restart: {MAX_AUTO_RESTARTS} restarts in a row used")
                    plan = (
                        f"Авто-рестарт больше не выполняю: уже было {MAX_AUTO_RESTARTS} подряд.\n"
                        "Запуск вручную: tools\\nssm.exe restart JoyWatcher"
                    )

                send_tg(
                    "❌ JoyOfThisDay бот остановился.\n"
                    f"Код: {code_text}\n"
                    f"Причина: {reason}\n"
                    f"{plan}\n"
                    "Подробности: logs/joybot.proc.log"
                )

                proc = None
                bot_pid = None

            else:
                reason = summarize_error_text(new_log)
                if reason and not health_alert_sent:
                    send_tg(
                        "⚠️ JoyOfThisDay: процесс бота жив, но в логе появилась ошибка.\n"
                        f"Причина: {reason}\n"
                        "Авто-рестарт не выполняю.\n"
                        "Подробности: logs/joybot.proc.log"
                    )
                    health_alert_sent = True

        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("python scripts\\watcher.py start|stop|status|run")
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