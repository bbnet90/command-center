"""Package installation manager for Command Center modules."""
import asyncio
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tempfile

from .catalog import ID, PROJECT, REF, Module, valid_source
from .catalog_store import load_catalog
from .distributions import normalized
from .plugins import distribution_name
from .rendering import line


@dataclass(frozen=True)
class Environment:
    prefix: Path
    base_prefix: Path
    executable: str
    pipx: bool
    managed: bool

    pipx_home: Path | None = None

    @property
    def uses_pipx(self) -> bool:
        root = self.prefix.parent.parent
        return (self.pipx and self.prefix != self.base_prefix
                and self.prefix.parent.name == "venvs"
                and (root == self.pipx_home or root.name == "pipx"))

    @property
    def target_python(self) -> str:
        if not self.uses_pipx or self.prefix.name == "command-center":
            return self.executable
        relative = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        return str(self.prefix.parent / "command-center" / relative)

    @classmethod
    def current(cls):
        marker = Path(sysconfig.get_path("stdlib")) / "EXTERNALLY-MANAGED"
        home = os.environ.get("PIPX_HOME")
        return cls(Path(sys.prefix), Path(sys.base_prefix), sys.executable,
                   bool(shutil.which("pipx")), marker.is_file(), Path(home) if home else None)


@dataclass(frozen=True)
class Plan:
    argv: list[str]
    blocked: bool = False


def build_spec(module: Module) -> str:
    source, ref = module.source, module.ref
    if not valid_source(source) or (ref is not None and not REF.fullmatch(ref)):
        raise ValueError("Invalid package spec")
    if ref is None:
        return source
    if source.startswith("git+"):
        return f"{source}@{ref}"
    if "/" in ref:
        raise ValueError("Invalid exact version")
    return f"{source}=={ref}"


def plan(env: Environment, *, module: Module | None = None, dist: str | None = None) -> Plan:
    if (module is None) == (dist is None):
        raise ValueError("Expected one package")
    if dist is not None and not PROJECT.fullmatch(dist):
        raise ValueError("Invalid distribution name")
    if not Path(env.executable).is_absolute():
        raise ValueError("Expected an absolute interpreter path")
    venv = env.prefix != env.base_prefix
    pipx = env.uses_pipx
    if module is not None:
        spec = build_spec(module)
        if pipx or (not venv and env.managed):
            return Plan(["pipx", "inject", "command-center", spec], not pipx)
        args = ["install"] if venv else ["install", "--user"]
        args.append(spec)
    else:
        args = ["uninstall", "-y", dist]
        if pipx or (not venv and env.managed):
            return Plan(["pipx", "runpip", "command-center", *args], not pipx)
    return Plan([env.executable, "-m", "pip", *args])


async def report_orphan(source, env, runner, workdir, emit=line):
    emit("Paket kuruldu ama panel kaydı bulunamadı.")
    emit("Modül henüz command_center.panels giriş noktası sunmuyor olabilir.")
    try:
        result = await runner([env.target_python, "-m", "command_center.distributions", source],
                              cwd=workdir, capture_output=True, text=True)
        dist = result.stdout.removesuffix("\n")
        if result.returncode == 0 and PROJECT.fullmatch(dist):
            emit("Kaldırmak için:")
            emit(shlex.join(plan(env, dist=dist).argv), plain=True)
            return
    except (OSError, ValueError):
        pass
    emit("Kurulan paketin adı belirlenemedi.")


def report_manual_install(operation, emit):
    emit("Elle kurmak için:")
    emit(shlex.join(operation.argv), plain=True)


async def _default_runner(argv, *, emit=None, cwd, capture_output=False, text=True):
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE if capture_output else asyncio.subprocess.STDOUT,
    )
    try:
        stdout_chunks = []
        stderr_chunks = []

        async def read_stream(stream, chunks, is_stderr=False):
            while True:
                line = await stream.readline()
                if not line:
                    break
                decoded = line.decode("utf-8", errors="replace").rstrip("\n")
                if not is_stderr and emit is not None:
                    emit(decoded)
                chunks.append(decoded)

        if capture_output:
            await asyncio.gather(
                read_stream(proc.stdout, stdout_chunks),
                read_stream(proc.stderr, stderr_chunks, is_stderr=True),
            )
            out = "\n".join(stdout_chunks)
            err = "\n".join(stderr_chunks)
        else:
            await read_stream(proc.stdout, stdout_chunks)
            out = "\n".join(stdout_chunks)
            err = None

        returncode = await proc.wait()
        return subprocess.CompletedProcess(argv, returncode, out, err)
    finally:
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()


async def manage(action, key, yes, entries, *, env=None, runner=None, emit=line, confirm=None, catalog=None) -> int:
    if action not in ("add", "remove"):
        raise ValueError("Unknown package operation")
    if runner is None:
        runner = _default_runner
    env = env or Environment.current()
    adding = action == "add"
    if not ID.fullmatch(key) and (adding or key not in entries):
        emit("Geçersiz modül kimliği.")
        return 2
    try:
        managed = False
        if adding:
            if key in entries:
                from .command_panels import CommandPanel
                if isinstance(entries[key], CommandPanel) and not entries[key].managed:
                    emit("Bu komut paneli elle yapılandırılmış. Mevcut kayıt korunuyor.")
                else:
                    emit("Bu modül zaten kurulu.")
                return 0
            selected_catalog = catalog or load_catalog()
            modules = selected_catalog.modules
            item = modules.get(key)
            if item is None:
                if key in selected_catalog.invalid:
                    emit(f"Katalog girişi geçersiz: {key}")
                    emit(selected_catalog.invalid[key])
                    return 1
                emit(f"Bilinmeyen modül: {key}")
                matches = get_close_matches(key, modules)
                if matches:
                    emit("Benzer kimlikler: " + ", ".join(matches))
                return 1
            if item.blocked:
                emit(f"! {item.title}: {item.blocked}. Kurulum yapılmadı.")
                return 1
            managed = item.installer is not None or item.kind == "manifest"
            if not managed and item.kind != "panel":
                emit("Bu tür henüz desteklenmiyor")
                return 1
            if managed:
                from .managed import prefixes
                emit(f"Kurulum dizini: {prefixes(key)}", plain=True)
            else:
                operation = plan(env, module=item)
            emit(item.title + item.size_label, plain=True)
            emit(item.source, plain=True)
            emit(item.sha256 or item.ref or "sürüme sabitlenmemiş", plain=True)
        else:
            if key not in entries:
                emit("Bu panel kurulu değil.")
                return 1
            managed = getattr(entries[key], "managed", False)
            if managed:
                emit(f"Kaldırılacak komut modülü: {key} (veriler korunur)")
            else:
                dist = distribution_name(entries[key])
                if not dist:
                    emit("Panelin paket adı belirlenemedi.")
                    return 1
                operation = plan(env, dist=dist)
                affected = sorted(k for k, ep in entries.items()
                                  if normalized(distribution_name(ep) or "") == normalized(dist))
                emit(f"Kaldırılacak paket: {dist}")
                emit("Etkilenen paneller: " + ", ".join(affected))
                if len(affected) > 1:
                    emit("Dikkat: Bu paketin tüm panelleri kaldırılacak.")
        if not managed and operation.blocked:
            emit("Sistem Python ortamı dışarıdan yönetiliyor. Önce command-center aracını pipx ile veya bir sanal ortama kurun.")
            emit("pipx ile kurduktan sonra:")
        if not managed:
            emit(shlex.join(operation.argv), plain=True)
        if adding:
            emit("Bu işlem üçüncü taraf kod kurar.")
            if item.installer == "pip-wheel":
                emit("Paketin bağımlılıkları PyPI'dan indirilir; katalog onları doğrulamaz.")
        if not managed and operation.blocked:
            return 1
        if confirm is not None:
            if not await confirm():
                emit("İşlem iptal edildi.")
                return 0
        elif not yes:
            if not sys.stdin.isatty():
                emit("Etkileşimsiz kullanım için --yes gerekli.")
                return 1
            if input("Devam edilsin mi? [e/H] ").strip().casefold() != "e":
                emit("İşlem iptal edildi.")
                return 0
        if managed:
            from .managed import install, remove
            if adding and item.kind == "manifest":
                from .manifest import install
            elif adding and item.installer == "pip-wheel":
                from .wheel import install
            try:
                if adding:
                    emit("Paket indiriliyor ve kuruluyor...")
                    await install(item, runner)
                else:
                    emit("Paket kaldırılıyor...")
                    await remove(key, entries[key].argv[0])
                    from .updates import forget
                    forget(key)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                emit(str(exc))
                return 1
            emit("Kuruldu ve bağlandı." if adding else "Paket kaldırıldı.")
            return 0
        emit("İşlem başlatılıyor...")
        with tempfile.TemporaryDirectory() as workdir:
            try:
                result = await runner(operation.argv, cwd=workdir)
            except (OSError, subprocess.SubprocessError) as exc:
                emit(f"Paket işlemi başlatılamadı: {exc}")
                if adding:
                    report_manual_install(operation, emit)
                return 1
            if result.returncode:
                emit("Paket işlemi başarısız.")
                if adding:
                    report_manual_install(operation, emit)
                return 1
            check = await runner([env.target_python, "-m", "command_center", "list", "--plain"],
                                 cwd=workdir, capture_output=True, text=True)
            if adding and not check.returncode and key not in check.stdout.splitlines():
                await report_orphan(item.source, env, runner, workdir, emit)
                return 1
        if check.returncode:
            emit("Panel kayıtları doğrulanamadı.")
            return 1
        installed = set(check.stdout.splitlines())
        if not adding and installed.intersection(affected):
            emit("Kaldırma doğrulanamadı.")
            return 1
        if not adding:
            from .updates import forget
            for module_key in (affected if not managed else [key]):
                forget(module_key)
        emit("Kuruldu ve bağlandı." if adding else "Paket kaldırıldı.")
        return 0
    except (EOFError, KeyboardInterrupt):
        emit("İşlem kesildi.")
        return 1
    except (OSError, ValueError):
        emit("Paket işlemi gerçekleştirilemedi.")
    return 1