"""Maintainer tool for the signed catalog. Not shipped with the app.

    python tools/catalog_sign.py keygen KEYFILE
    python tools/catalog_sign.py sign CATALOG KEYFILE [--days N] [--bundle SNAPSHOT]
    python tools/catalog_sign.py verify CATALOG [SIGNATURE]

Run it on your own computer. The private key never goes into a repository,
a phone or any tool that is not yours.
"""
import argparse
from datetime import date, timedelta
from getpass import getpass
from pathlib import Path
import os
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from command_center import signing
from command_center.catalog import metadata, parse


def raw_public(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def load_key(path: Path) -> Ed25519PrivateKey:
    pem = path.read_bytes()
    try:
        return serialization.load_pem_private_key(pem, password=None)
    except TypeError:
        return serialization.load_pem_private_key(pem, password=getpass("Anahtar parolası: ").encode())


def with_header(text: str, sequence: int, expires: date) -> str:
    lines = text.splitlines()
    body = next((i for i, line in enumerate(lines) if line.startswith("[[")), len(lines))
    header = [line for line in lines[:body] if not re.match(r"\s*(sequence|expires)\s*=", line)]
    at = next((i for i, line in enumerate(header) if re.match(r"\s*format\s*=", line)), None)
    if at is None:
        raise SystemExit("Katalogda 'format = 1' satırı yok")
    header[at + 1:at + 1] = [f"sequence = {sequence}", f"expires = {expires.isoformat()}"]
    return "\n".join(header + lines[body:]) + "\n"


def keygen(args) -> int:
    if args.keyfile.exists():
        raise SystemExit(f"{args.keyfile} zaten var; üzerine yazmıyorum")
    password = getpass("Yeni anahtar için parola (boş = parolasız): ")
    if password != getpass("Parolayı tekrar yaz: "):
        raise SystemExit("Parolalar uyuşmadı")
    key = Ed25519PrivateKey.generate()
    encryption = (serialization.BestAvailableEncryption(password.encode()) if password
                  else serialization.NoEncryption())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, encryption)
    descriptor = os.open(args.keyfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(pem)
    public = raw_public(key)
    print(f"Özel anahtar yazıldı: {args.keyfile}  (yedeğini al, kimseyle paylaşma)")
    print(f"Anahtar kimliği: {signing.key_id(public)}")
    print(f"Açık anahtar (src/command_center/signing.py içindeki TRUSTED_KEYS'e ekle):\n{public.hex()}")
    return 0


def sign(args) -> int:
    key = load_key(args.keyfile)
    original = args.catalog.read_bytes()
    sequence = (metadata(original)[0] or 0) + 1
    expires = date.today() + timedelta(days=args.days)
    data = with_header(original.decode("utf-8"), sequence, expires).encode()
    modules, dropped = parse(data, "remote")
    if not modules or dropped:
        raise SystemExit(f"Katalogda geçersiz girdi var ({dropped}); imzalamadım")
    signature = signing.signature_line(raw_public(key), key.sign(data))
    signing.verify(data, signature, {signing.key_id(raw_public(key)): raw_public(key)})
    args.catalog.write_bytes(data)
    args.catalog.with_name(args.catalog.name + ".sig").write_bytes(signature)
    if args.bundle:
        args.bundle.write_bytes(data)
    print(f"İmzalandı: sıra {sequence}, son geçerlilik {expires.isoformat()}, {len(modules)} modül")
    print(f"Yazılan: {args.catalog}, {args.catalog.name}.sig" + (f", {args.bundle}" if args.bundle else ""))
    return 0


def check(args) -> int:
    data = args.catalog.read_bytes()
    signature = (args.signature or args.catalog.with_name(args.catalog.name + ".sig")).read_bytes()
    try:
        signing.verify(data, signature)
    except ValueError as exc:
        print(f"HATA: {exc}")
        return 1
    sequence, expires = metadata(data)
    print(f"Geçerli imza. Sıra: {sequence}, son geçerlilik: {expires}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("keygen", help="yeni anahtar çifti üret")
    one.add_argument("keyfile", type=Path)
    two = commands.add_parser("sign", help="kataloğu imzala")
    two.add_argument("catalog", type=Path)
    two.add_argument("keyfile", type=Path)
    two.add_argument("--days", type=int, default=180, help="imzanın geçerli kalacağı gün sayısı")
    two.add_argument("--bundle", type=Path, help="çatıyla gelen listeye aynı dosyayı kopyala")
    three = commands.add_parser("verify", help="uygulamadaki anahtarlarla imzayı doğrula")
    three.add_argument("catalog", type=Path)
    three.add_argument("signature", type=Path, nargs="?")
    args = parser.parse_args()
    return {"keygen": keygen, "sign": sign, "verify": check}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
