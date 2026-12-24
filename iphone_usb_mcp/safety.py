"""Local OCR and the checks every touch passes through before it is sent."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Matched as whole words anywhere in the label under the finger.
BLOCKED = re.compile(
    r"\b(delete|remove|erase|uninstall|offload|trash|clear|reset|discard|unsubscribe|"
    r"apagar|eliminar|remover|desinstalar|limpar|lixo|repor|descartar|excluir|"
    r"send|buy|purchase|pay|transfer|subscribe|install|sign out|log out|turn off|shut down|restart|"
    r"enviar|comprar|pagar|transferir|subscrever|assinar|instalar|publicar|terminar sessao|desligar|reiniciar)\b"
)
# Too common in prose, so only blocked when they are the entire label.
BLOCKED_EXACT = {"get", "obter", "post", "update", "atualizar", "update all", "atualizar tudo"}
# Neutral buttons that become dangerous while a destructive question is on screen.
CONFIRM = {"ok", "yes", "sim", "confirm", "confirmar", "continue", "continuar", "done", "concluido"}

# The Weather widget's temperature line, e.g. "H:16° L:8°" after normalise(); OCR may misread the first colon.
HIGH_LOW = re.compile(r"h\D{0,2}\d{1,2}\D{0,3}l\D{0,2}\d{1,2}\D?")

MAX_HORIZONTAL = 0.40  # a longer sideways swipe can fully trigger "delete" on a list row


# Screens where Return may send a message instead of adding a line.
CHAT = re.compile(r"\b(imessage|text message|sms|rcs|whatsapp|message|mensagem|messages|mensagens|reply|responder)\b")


class Blocked(Exception):
    """The action was refused before anything was sent to the phone."""


@dataclass(frozen=True)
class Text:
    """Recognised text; the box is in 0..1 fractions of the screen, origin top-left."""

    text: str
    x: float
    y: float
    w: float
    h: float


def normalise(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(plain.lower().split())


def is_blocked_label(text: str) -> bool:
    label = normalise(text)
    return label in BLOCKED_EXACT or bool(BLOCKED.search(label))


def is_clear_sky(t: Text, texts: list[Text]) -> bool:
    """True for the Weather widget's "Clear": the whole label, with the temperatures right below it."""
    return normalise(t.text) == "clear" and any(
        HIGH_LOW.fullmatch(normalise(o.text)) and 0 < o.y - t.y < 0.035 and abs(o.x - t.x) < 0.03 for o in texts
    )


def check_tap(texts: list[Text], x: float, y: float) -> None:
    pad_x, pad_y = 0.06, 0.02
    under = [
        t for t in texts
        if t.x - pad_x <= x <= t.x + t.w + pad_x and t.y - pad_y <= y <= t.y + t.h + pad_y
    ]
    for t in under:
        if is_blocked_label(t.text):
            raise Blocked(f"Tap refused: '{t.text}' looks destructive, or sends, buys or installs something.")
    if any(normalise(t.text) in CONFIRM for t in under) and any(
        is_blocked_label(t.text) and not is_clear_sky(t, texts) for t in texts
    ):
        raise Blocked("Tap refused: this confirms something while a blocked action is on screen.")


def check_enter(texts: list[Text]) -> None:
    for t in texts:
        if CHAT.search(normalise(t.text)) or is_blocked_label(t.text):
            raise Blocked(f"Return refused: with '{t.text}' on screen it could send or confirm something.")


def check_swipe(x1: float, x2: float) -> None:
    if abs(x2 - x1) > MAX_HORIZONTAL:
        raise Blocked(f"Swipe refused: sideways swipes are limited to {MAX_HORIZONTAL:.0%} of the width.")


def ocr(png: bytes) -> list[Text]:
    """Recognise text with Apple's Vision framework. Nothing leaves the Mac."""
    import Vision
    from Foundation import NSData

    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setRecognitionLanguages_(["pt-PT", "pt-BR", "en-US"])
    request.setUsesLanguageCorrection_(False)
    data = NSData.dataWithBytes_length_(png, len(png))
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, None)
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise RuntimeError(f"OCR failed: {error}")
    found = []
    for item in request.results() or []:
        box = item.boundingBox()  # Vision's origin is bottom-left
        found.append(Text(
            str(item.topCandidates_(1)[0].string()),
            box.origin.x, 1 - box.origin.y - box.size.height, box.size.width, box.size.height,
        ))
    return sorted(found, key=lambda t: (round(t.y, 2), t.x))
