"""Install a pinned release wheel as a command module in its own virtual environment."""
import asyncio
from email.parser import Parser
import hashlib
from http.client import HTTPException
import io
import os
from pathlib import Path
import sys
import tempfile
from uuid import uuid4
import zipfile
import zlib

from .text import clean

METADATA_LIMIT = 1024 * 1024


def wheel_version(data: bytes) -> str:
    """Return the version declared inside the wheel, or raise ValueError."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            found = [info for info in archive.infolist()
                     if info.filename.count("/") == 1 and info.filename.endswith(".dist-info/METADATA")]
            if len(found) != 1 or found[0].file_size > METADATA_LIMIT:
                raise ValueError("Paket içeriği geçersiz.")
            version = Parser().parsestr(archive.read(found[0]).decode("utf-8"))["Version"]
    except (zipfile.BadZipFile, zlib.error, UnicodeDecodeError, NotImplementedError,
            RuntimeError, EOFError) as exc:
        raise ValueError("Paket içeriği geçersiz.") from exc
    if not version:
        raise ValueError("Paket sürümü geçersiz.")
    return version


async def install(item, runner, emit=None):
    """Download, verify and try out a wheel; register it only if everything works."""
    from . import managed
    if os.name == "nt":
        raise ValueError("pip-wheel Windows'ta desteklenmiyor.")

    async def run(message, argv, cwd):
        result = await runner(argv, cwd=cwd, capture_output=True, text=True)
        if result.returncode:
            detail = clean(result.stderr or result.stdout or "").strip()[-300:]
            raise ValueError(f"{message} {detail}".strip())

    path = managed.record(item.id)
    with managed.exclusive():
        if path.exists():
            raise ValueError("Modül kaydı zaten var.")
        try:
            data = await managed.download(item.source, emit)
        except HTTPException as exc:
            raise ValueError("Paket indirilemedi.") from exc
        if hashlib.sha256(data).hexdigest() != item.sha256:
            raise ValueError("SHA-256 uyuşmuyor.")
        version = wheel_version(data)
        token = uuid4().hex
        prefix = managed.prefixes(item.id) / token
        prefix.mkdir(parents=True)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                # pip reads the name, version and platform from the file name.
                wheel = Path(tmp) / item.source.rsplit("/", 1)[1]
                wheel.write_bytes(data)
                if emit:
                    emit(f"Sürüm {version} doğrulandı, kuruluyor...")
                # -I keeps PYTHONPATH and the user's own packages out of the installation.
                await run("Sanal ortam oluşturulamadı.",
                          [sys.executable, "-I", "-m", "venv", str(prefix)], tmp)
                await run("pip kurulumu başarısız.",
                          [str(prefix / "bin" / "python"), "-I", "-m", "pip", "install",
                           "--only-binary=:all:", "--no-input", "--disable-pip-version-check",
                           str(wheel)], tmp)
            if not (prefix / "bin" / item.executable).is_file():
                raise ValueError(f"Pakette {item.executable} komutu yok.")
            if emit:
                emit("Panel komutu deneniyor...")
            row = await asyncio.to_thread(managed.described_row, item, token, version)
            managed.write_record(item.id, row)
        except BaseException:
            managed.discard(prefix)
            raise
