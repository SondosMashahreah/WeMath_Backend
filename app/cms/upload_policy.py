from io import BytesIO
from PIL import Image
"""Validation of names, containers and file signatures. Not a malware scanner."""
import re
from fastapi import HTTPException

EXTENSIONS = {
    "image/png": {"png"}, "image/jpeg": {"jpg", "jpeg"}, "image/webp": {"webp"},
    "application/pdf": {"pdf"}, "video/mp4": {"mp4", "m4v"}, "video/webm": {"webm"},
    "application/octet-stream": {"docx", "xlsx", "pptx", "html", "htm"},
}


def check_name(name):
    if (any(ord(c)<32 or ord(c)==127 for c in name) or name != name.strip() or not name.rpartition(".")[0].strip(". ")
            or re.search(r"[\\/:\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", name)):
        raise HTTPException(422, "اختاري اسم ملف واضحًا دون مسارات أو رموز تحكّم")


def check_format(name, mime, data):
    if name.rsplit(".", 1)[-1].lower() not in EXTENSIONS.get(mime, ()):
        raise HTTPException(415, "امتداد الملف لا يطابق نوعه")
    if mime == "image/png":
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        valid = (data[12:16] == b"IHDR" and 0 < width * height <= 25_000_000
                 and data.endswith(b"IEND\xaeB\x60\x82"))
    elif mime == "image/jpeg":
        valid = data.endswith(b"\xff\xd9") and b"\xff\xda" in data
    elif mime == "image/webp":
        valid = (int.from_bytes(data[4:8], "little") + 8 == len(data)
                 and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X"))
    else:
        return
    expected = {"image/png":"PNG","image/jpeg":"JPEG","image/webp":"WEBP"}[mime]
    if valid:
        try:
            with Image.open(BytesIO(data), formats=[expected]) as image:
                if image.width * image.height > 25_000_000:
                    raise ValueError
                image.verify()
            with Image.open(BytesIO(data), formats=[expected]) as image:
                image.load()
        except (OSError, ValueError, SyntaxError, IndexError, KeyError, Image.DecompressionBombError, EOFError, OverflowError):
            valid = False
    if not valid:
        raise HTTPException(415, "الصورة غير مكتملة أو أبعادها غير مدعومة")


def office_members_allowed(archive):
    names = set()
    for entry in archive.infolist():
        path = entry.filename.replace("\\", "/").casefold()
        if (path.startswith("/") or ".." in path.split("/") or ":" in path or path in names
                or entry.flag_bits & 1 or entry.compress_type not in (0, 8)
                or (entry.external_attr >> 16) & 0o170000 == 0o120000
                or path.endswith(("vbaproject.bin", ".exe", ".dll", ".js", ".vbs", ".cmd", ".ps1", ".com", ".scr", ".bat", ".msi", ".hta", ".lnk"))
                or "/activex/" in path or "/embeddings/" in path):
            return False
        names.add(path)
    return True
