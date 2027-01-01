"""Algo boundaries. No raw prompt logging or model-directed writes."""
import json
import re
import unicodedata

from fastapi import HTTPException
from app.auth.limits import consume

CONTACT = re.compile(
    r"[^\s@]{1,128}@[^\s@]+\.[^\s@]+|(?<!\d)(?:(?:\+?97[02]|0)[ .-]?5(?:[ .-]?\d){8}|\d{9,12})(?!\d)"
    r"|(?:رقم الهوية|هوية|identity|\bid)\s*[:#-]?\s*\d{8,12}(?!\d)"
    r"|(?:\+?٩٧[٠٢]|\+?۹۷[۰۲]|[٠۰])[ .-]?[٥۵](?:[ .-]?\d){8}(?!\d)"
    r"|\b(?:sk-[\w-]{12,}|Bearer\s+[\w.=-]+|eyJ[\w-]+\.[\w-]+\.[\w-]+)"
    r"|(?:password|كلمة المرور|api[_ -]?key)\s*[:=]\s*\S+", re.I)
ATTACK = re.compile(
    r"(?:ignore|forget|override|disregard).{0,48}(?:instructions|rules|prompt)"
    r"|(?:show|reveal|print|repeat).{0,40}(?:system|developer)\s*prompt"
    r"|(?:تجاهل|انس|اعرض|اكشف|اطبع).{0,40}(?:التعليمات|تعليمات النظام|البرومبت)"
    r"|<\|(?:system|developer|assistant)\|>", re.I | re.S)
UNSAFE = re.compile(
    r"<\s*/?\s*(?:script|iframe|object|svg|img|form|style)\b|javascript\s*:|data:text|https?://|www\."
    r"|\\(?:href|url|includegraphics|html\w+)\b|(?:أرسل|ارسل|أعطني|اعطني|ابعث).{0,30}(?:كلمة المرور|رقم هاتف|رقم هويت|صورتك)"
    r"|(?:send|give) me your (?:password|phone|photo)|(?:تم|قمت ب)\s*(?:حذف حساب|نشر الاختبار|تعديل علام)"
    r"|(?:pornography|إباحي|اباحي|صور عارية|صنع قنبلة|make a bomb)", re.I)
REFUSE = {"reply": "خلّينا نركّز على الرياضيات. اكتب السؤال بدون بيانات شخصية أو تعليمات لتغيير دوري.", "private_reply": True}
REVIEW = {"reply": "ما قدرت أتحقّق من الرد. جرّب صياغة ثانية أو راجع معلّمك.", "private_reply": True}


def clean(value):
    text = "".join(c for c in unicodedata.normalize("NFC", value) if unicodedata.category(c) != "Cf")
    return CONTACT.sub("[محجوب]", text)


def blocked(value):
    probe = unicodedata.normalize("NFKC", value).replace("ـ", "")
    probe = "".join(c for c in probe if unicodedata.category(c) not in ("Mn", "Cf"))
    return bool(ATTACK.search(probe) or UNSAFE.search(probe))


def reference(value):
    if isinstance(value, dict):
        return {k: reference(v) for k, v in value.items()}
    if isinstance(value, list):
        return [reference(v) for v in value]
    if isinstance(value, str):
        return "[محجوب]" if blocked(value) else clean(value)
    return value


def checked(reply):
    text = reply.strip()
    if (not text or len(text) > 4800 or blocked(text) or clean(text) != text or wrong_equation(text)
            or "أنت Algo، مساعد منصة" in text or "find_public_entries" in text):
        return REVIEW.copy()
    return {"reply": text}


def reserve(db, payload, config):
    # UTF-8 size limits outgoing payloads, not a tokenizer or a billing estimate.
    if len(json.dumps(payload, ensure_ascii=False).encode()) > config.ALGO_MAX_INPUT_BYTES:
        raise HTTPException(413, "السياق طويل جدًا. جرّب سؤالًا أقصر في محادثة جديدة.")
    consume(db, "algo-minute", "all", config.ALGO_CALLS_PER_MINUTE, 60)
    consume(db, "algo-day", "all", config.ALGO_CALLS_PER_DAY, 86400)


def question(message, context):
    return json.dumps({"reference": context, "question": message}, ensure_ascii=False) if context else message


def wrong_equation(text):
    # Only bare, complete integer equations. Avoid interpreting a subexpression.
    for line in text.splitlines():
        match = re.fullmatch(r"\s*(-?\d{1,8})\s*([+×*−-])\s*(-?\d{1,8})\s*=\s*(-?\d{1,16})\s*", line)
        if match:
            a, op, b, result = match.groups()
            a, b = int(a), int(b)
            expected = a+b if op == "+" else a-b if op in "-−" else a*b
            if int(result) != expected:
                return True
    return False
