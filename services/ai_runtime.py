# -*- coding: utf-8 -*-
"""本地 AI 服务按需启停

主程序启动时不再常驻 Ollama 与 GPT-SoVITS（洛琪希语音），改为：
- 首次 AI 对话 / 批改 / 状态探测时拉起 Ollama；
- 首次日语语音合成时后台拉起 GPT-SoVITS，空闲 20 分钟自动退出释放显存。

设置项 ai_warm_on_start=1 可恢复“启动即预热”（默认关闭）。
"""
import os
import threading
import time

ROXY_IDLE_SECONDS = 20 * 60
ROXY_RETRY_SECONDS = 5 * 60
OLLAMA_START_WAIT = 6.0

_lock = threading.Lock()
_roxy_proc = None
_roxy_last_used = 0.0
_roxy_starting = False
_roxy_last_attempt = 0.0

_ollama_proc = None
_ollama_last_used = 0.0

_monitor_started = False


def _project_root():
    from config import STORAGE_DIR
    return os.path.dirname(STORAGE_DIR)


def warm_on_start():
    """设置页开关：启动时预热本地 AI（默认关闭）"""
    try:
        from models.database import get_setting
        return get_setting("ai_warm_on_start", "0") == "1"
    except Exception:
        return False


def is_local_ollama():
    """当前 AI 配置是否指向本机 Ollama"""
    try:
        from services.ai_writer import get_ai_config
        base = (get_ai_config().get("base_url") or "").lower()
    except Exception:
        return False
    return "127.0.0.1:11434" in base or "localhost:11434" in base


def ollama_online(timeout=1.5):
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/version", timeout=timeout):
            return True
    except Exception:
        return False


def _find_ollama():
    app_dir = os.path.join(_project_root(), ".cache", "ollama", "app")
    server = os.path.join(app_dir, "ollama.exe")
    tray = os.path.join(app_dir, "ollama app.exe")
    if os.path.exists(server):
        return [server, "serve"]
    if os.path.exists(tray):
        return [tray]
    return None


def _child_env():
    """子进程环境：打包版需剔除 _internal，避免 ollama 加载并锁住其中的 DLL"""
    import sys
    if not getattr(sys, "frozen", False):
        return None
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    base = getattr(sys, "_MEIPASS", "")
    if base:
        target = os.path.normcase(os.path.normpath(base))
        keep = [
            p for p in env.get("PATH", "").split(os.pathsep)
            if p and os.path.normcase(os.path.normpath(p)) != target
        ]
        env["PATH"] = os.pathsep.join(keep)
    return env


def ensure_ollama(wait=None):
    """本地 Ollama 未运行时自动拉起；返回最终是否在线"""
    global _ollama_proc, _ollama_last_used

    if not is_local_ollama():
        return False
    if ollama_online():
        _ollama_last_used = time.time()
        return True

    args = _find_ollama()
    if not args:
        return False

    with _lock:
        proc = _ollama_proc
        if proc is None or proc.poll() is not None:
            try:
                import subprocess
                kwargs = {}
                if os.name == "nt":
                    kwargs["creationflags"] = (
                        subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                    )
                _ollama_proc = subprocess.Popen(
                    args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    env=_child_env(), **kwargs
                )
            except Exception:
                return False

    deadline = time.time() + (OLLAMA_START_WAIT if wait is None else wait)
    while time.time() < deadline:
        if ollama_online(0.8):
            _ollama_last_used = time.time()
            return True
        time.sleep(0.3)
    return False


def roxy_online(timeout=1):
    try:
        from services import tts
        return tts.roxy_available(timeout=timeout)
    except Exception:
        return False


def roxy_installed():
    """洛琪希语音的模型、运行环境与参考音频是否齐全"""
    try:
        from services import tts
        root = _project_root()
        paths = (
            os.path.join(root, ".cache", "gsv", "GPT-SoVITS-main"),
            os.path.join(root, ".cache", "py310", "python", "python.exe"),
            tts.ROXY_REF,
        )
        return all(os.path.exists(p) for p in paths)
    except Exception:
        return False


def ensure_roxy():
    """日语语音合成前调用：在线返回 True；离线则后台启动并返回 False

    首次请求不等待模型加载（约 1 分钟），本次先由 edge-tts 回退发声。
    """
    global _roxy_proc, _roxy_last_used, _roxy_starting, _roxy_last_attempt

    if roxy_online(1):
        _roxy_last_used = time.time()
        return True

    _roxy_last_used = time.time()
    now = time.time()
    with _lock:
        if _roxy_starting:
            return False
        proc = _roxy_proc
        if proc is not None and proc.poll() is None:
            return False
        if now - _roxy_last_attempt < ROXY_RETRY_SECONDS:
            return False
        _roxy_starting = True
        _roxy_last_attempt = now

    threading.Thread(target=_start_roxy, daemon=True).start()
    return False


def _start_roxy():
    global _roxy_proc, _roxy_starting
    try:
        from services import tts
        if not roxy_installed():
            return
        root = _project_root()
        gsv = os.path.join(root, ".cache", "gsv", "GPT-SoVITS-main")
        py = os.path.join(root, ".cache", "py310", "python", "python.exe")

        import subprocess
        env = os.environ.copy()
        env["PATH"] = os.path.join(root, ".cache", "gsv", "bin") + os.pathsep + env.get("PATH", "")
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = (
                subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            )
        proc = subprocess.Popen(
            [py, "api_v2.py", "-c", "GPT_SoVITS/configs/tts_infer.yaml", "-p", "9880"],
            cwd=gsv, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            **kwargs,
        )
        with _lock:
            _roxy_proc = proc
            _roxy_last_used = time.time()
    except Exception:
        pass
    finally:
        with _lock:
            _roxy_starting = False


def touch_roxy():
    """刷新洛琪希语音服务最近使用时间"""
    global _roxy_last_used
    _roxy_last_used = time.time()


def _terminate(proc, timeout=5):
    try:
        proc.terminate()
        try:
            proc.wait(timeout=timeout)
        except Exception:
            proc.kill()
    except Exception:
        pass


def reap_idle(now=None):
    """回收空闲超时的洛琪希语音服务；返回是否回收了进程"""
    global _roxy_proc
    now = time.time() if now is None else now

    with _lock:
        proc = _roxy_proc
    if proc is None:
        return False
    if proc.poll() is not None:
        with _lock:
            _roxy_proc = None
        return False
    if now - _roxy_last_used <= ROXY_IDLE_SECONDS:
        return False

    _terminate(proc)
    with _lock:
        _roxy_proc = None
    return True


def start_idle_monitor():
    """启动后台空闲回收线程（每分钟检查一次）"""
    global _monitor_started
    with _lock:
        if _monitor_started:
            return
        _monitor_started = True
    threading.Thread(target=_monitor_loop, daemon=True).start()


def _monitor_loop():
    while True:
        time.sleep(60)
        try:
            reap_idle()
        except Exception:
            pass


def warm_all():
    """按设置预热本地 AI（后台线程，不阻塞启动）"""
    def run():
        try:
            ensure_ollama()
        except Exception:
            pass
        try:
            ensure_roxy()
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()


def shutdown():
    """退出时关闭由本程序拉起的本地 AI 进程"""
    global _roxy_proc, _ollama_proc
    with _lock:
        procs = [p for p in (_roxy_proc, _ollama_proc) if p is not None]
        _roxy_proc = None
        _ollama_proc = None
    for proc in procs:
        _terminate(proc)
