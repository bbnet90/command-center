"""Read explicitly configured command panels and bound their subprocesses."""
from dataclasses import dataclass, field
import json
import ntpath
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from threading import Lock, Thread, Timer

from .catalog import ID
from .config import settings
from .contract import refresh_interval, valid_argv, validate_list

MAX_OUTPUT = 65536


class CommandLookupError(ValueError):
    """A configured command cannot be safely launched."""


def resolve_command(argv, env=None):
    """Resolve a command for direct execution, preserving its arguments."""
    env = os.environ if env is None else env
    windows = os.name == "nt"
    path = ntpath if windows else os.path
    program = argv[0]
    if not path.dirname(program):
        search = env.get("PATH", os.defpath)
        if not search:
            raise CommandLookupError(f"PATH boş: {argv[0]} bulunamadı")
        if windows and env.get("PATHEXT") != os.environ.get("PATHEXT"):
            # which() only consults the parent PATHEXT. Respect a child override
            # without mutating the process environment in a dashboard thread.
            extensions = (env.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD").split(";")
            extensions = [ext for ext in extensions if ext]  # Filter empty
            names = [program + ext for ext in extensions]
            if program.lower().endswith(tuple(ext.lower() for ext in extensions)):
                names.insert(0, program)
            program = next((candidate for folder in search.split(path.sep) for name in names
                            if os.path.isfile(candidate := path.join(folder, name))), None)
        else:
            # Temporarily set PATHEXT for shutil.which if custom PATHEXT is provided
            old_pathext = os.environ.get("PATHEXT")
            if windows and env.get("PATHEXT") and env.get("PATHEXT") != os.environ.get("PATHEXT"):
                os.environ["PATHEXT"] = env["PATHEXT"]
            try:
                program = shutil.which(program, path=search)
            finally:
                if windows and env.get("PATHEXT") and env.get("PATHEXT") != os.environ.get("PATHEXT"):
                    if old_pathext is None:
                        os.environ.pop("PATHEXT", None)
                    else:
                        os.environ["PATHEXT"] = old_pathext
        if program is None:
            raise CommandLookupError(f"Komut bulunamadı: {argv[0]}; PATH'e eklenmiş mi?")
        program = path.abspath(program)
    resolved = [program, *argv[1:]]
    if windows and program.lower().endswith((".cmd", ".bat")):
        if any(char in program for char in '"%\r\n'):
            raise CommandLookupError("Windows toplu iş dosyasının yolunda güvenli olmayan karakter.")
        if any(char in arg for arg in resolved[1:] for char in '&|<>^%\"!()\r\n'):
            raise CommandLookupError("Windows toplu iş komutunda güvenli olmayan karakter.")
    return resolved


def kill_group(proc):
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass


class Processes:
    def __init__(self):
        self.lock = Lock()
        self.active = set()
        self.closed = False

    def start(self, argv, **kwargs):
        with self.lock:
            if self.closed:
                raise RuntimeError("Uygulama kapanıyor.")
            argv = resolve_command(argv, kwargs.get("env"))
            proc = subprocess.Popen(argv, start_new_session=os.name == "posix", **kwargs)
            self.active.add(proc)
            return proc

    def finish(self, proc):
        with self.lock:
            kill_group(proc)
            proc.wait()
            self.active.discard(proc)

    def close(self):
        with self.lock:
            self.closed = True
            for proc in self.active:
                kill_group(proc)


@dataclass
class CommandPanel:
    name: str
    argv: list[str]
    title: str
    opening: list[str] | None
    timeout: int
    processes: Processes = field(repr=False)
    env: dict | None = None
    managed: bool = False
    data_file_env: str | None = None
    list_argv: list[str] | None = None
    cwd: str | None = None

    def command_paths(self):
        for label, argv in (("panel", self.argv), ("open", self.opening), ("list", self.list_argv)):
            if argv:
                try:
                    yield label, resolve_command(argv, self.env)[0]
                except CommandLookupError as exc:
                    yield label, str(exc)

    def load(self):
        return self.read

    def read(self):
        result = self.read_json()
        if isinstance(result, dict):
            result.setdefault("title", self.title)
            if self.opening:
                # Keep the public panel contract independent of the prefix length.
                result["open"] = ([Path(self.opening[0]).stem, *self.opening[1:]]
                                  if self.managed else self.opening)
            elif self.managed:
                result.pop("open", None)  # Only the installed record decides what Enter runs.
            refresh = refresh_interval(result.get("refresh_seconds"))
            result.pop("refresh_seconds", None)
            if refresh is not None:
                result["refresh_seconds"] = refresh
        return result

    def read_list(self):
        if not self.list_argv:
            raise ValueError("Bu modül liste sağlamıyor.")
        return validate_list(self.read_json(self.list_argv))

    def read_json(self, argv=None):
        argv = self.argv if argv is None else argv
        home = self.cwd or (self.env or {}).get("HOME") or Path.home()
        proc = self.processes.start(argv, cwd=home, env=self.env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        diagnostics = bytearray()

        def drain_errors():
            with proc.stderr:
                while chunk := proc.stderr.read(8192):
                    diagnostics.extend(chunk[:MAX_OUTPUT - len(diagnostics)])

        reader = Thread(target=drain_errors, daemon=True)
        reader.start()
        expired = False

        def timeout():
            nonlocal expired
            expired = True
            kill_group(proc)

        timer = Timer(self.timeout, timeout)
        timer.daemon = True
        timer.start()
        try:
            with proc.stdout:
                raw = proc.stdout.read(MAX_OUTPUT + 1)
            if len(raw) > MAX_OUTPUT:
                raise ValueError("Çıktı 64 KiB sınırını aştı.")
            code = proc.wait()
            if expired:
                raise TimeoutError("Komut zaman aşımına uğradı.")
            if code:
                raise ValueError(f"Komut çıkış kodu: {code}")
        finally:
            timer.cancel()
            timer.join()
            self.processes.finish(proc)
            reader.join()
            sys.stderr.write(diagnostics.decode("utf-8", errors="replace"))
        return json.loads(raw.decode("utf-8"))


def configured(processes=None):
    entries, errors = {}, []
    rows = settings().get("command_panel", [])
    if not isinstance(rows, list):
        return {}, ["command_panel liste olmalı."]
    processes = processes or Processes()
    for index, row in enumerate(rows, 1):
        if isinstance(row, dict):
            key = row.get("id")
            title = row.get("title", key)
            seconds = row.get("timeout", 10)
            if (isinstance(key, str) and ID.fullmatch(key) and key not in entries
                    and isinstance(title, str) and title.strip()
                    and valid_argv(row.get("panel"))
                    and ("open" not in row or valid_argv(row["open"]))
                    and ("list" not in row or (valid_argv(row["list"])
                                               and row["list"][0] == row["panel"][0]))
                    and type(seconds) is int and 1 <= seconds <= 30):
                entries[key] = CommandPanel(key, row["panel"], title, row.get("open"), seconds, processes,
                                            list_argv=row.get("list"))
                continue
        errors.append(f"command_panel[{index}] geçersiz veya yinelenmiş.")
    from .managed import load_entries
    load_entries(entries, errors, processes)
    return entries, errors
