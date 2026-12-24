import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from iphone_usb_mcp.safety import Blocked, Text, check_enter, check_swipe, check_tap, is_blocked_label, ocr


@pytest.mark.parametrize("label", ["Delete App", "Eliminar app", "Remover do ecrã principal", "Enviar", "Comprar",
                                   "Terminar sessão", "Obter", "GET", "Apagar 3 itens",
                                   "Turn Off", "Restart", "Reiniciar"])
def test_blocked(label):
    assert is_blocked_label(label)


@pytest.mark.parametrize("label", ["Definições", "Calculadora", "Get started", "Wi-Fi", "Cancelar", "Deleted scenes"])
def test_allowed(label):
    assert not is_blocked_label(label)


def test_tap_depends_on_position():
    texts = [Text("Eliminar", .4, .5, .2, .03), Text("Wi-Fi", .1, .2, .2, .03)]
    check_tap(texts, .2, .21)
    with pytest.raises(Blocked):
        check_tap(texts, .5, .51)


def test_neutral_confirm_is_blocked_during_destructive_question():
    ok = Text("OK", .45, .6, .1, .03)
    check_tap([ok], .5, .61)
    with pytest.raises(Blocked):
        check_tap([ok, Text("Eliminar esta foto?", .3, .4, .4, .03)], .5, .61)


def test_long_sideways_swipe_blocked():
    check_swipe(.7, .35)
    with pytest.raises(Blocked):
        check_swipe(.95, .1)


def test_ocr_then_guard():
    image = Image.new("RGB", (1179, 2556), "white")
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 70)
    draw = ImageDraw.Draw(image)
    draw.text((400, 1500), "Eliminar app", fill="red", font=font)
    draw.text((100, 300), "Definições", fill="black", font=font)
    out = io.BytesIO()
    image.save(out, "PNG")
    texts = ocr(out.getvalue())
    assert len(texts) == 2
    check_tap(texts, .2, .13)
    with pytest.raises(Blocked):
        check_tap(texts, .5, .60)


def test_enter_refused_in_chats():
    check_enter([Text("Search", .1, .1, .2, .03)])
    for label in ("iMessage", "Mensagem", "Enviar"):
        with pytest.raises(Blocked):
            check_enter([Text(label, .1, .9, .2, .03)])


DONE = Text("Done", .77, .03, .08, .015)
CLEAR = Text("Clear", .10, .292, .09, .015)
TEMPS = Text("H:16° L:8°", .10, .312, .18, .015)


@pytest.mark.parametrize("temps", ["H:16° L:8°", "Hº16° L:8°", "H:-2° L:-10°"])
def test_done_allowed_with_clear_sky_in_weather_widget(temps):
    check_tap([DONE, CLEAR, Text(temps, .10, .312, .18, .015)], .808, .035)


@pytest.mark.parametrize("texts", [
    [CLEAR],                                                    # no temperatures
    [Text("Clear All", .10, .292, .15, .015), TEMPS],           # not the whole label
    [CLEAR, Text("H:16° L:8°", .10, .60, .18, .015)],           # temperatures far below
    [CLEAR, Text("H:16° L:8°", .60, .312, .18, .015)],          # temperatures in another column
    [CLEAR, TEMPS, Text("Delete Focus", .3, .8, .3, .02)],      # something else is destructive
    [CLEAR, TEMPS, Text("Clear", .6, .7, .1, .015)],            # a second, unrelated Clear
])
def test_done_still_blocked(texts):
    with pytest.raises(Blocked):
        check_tap([DONE, *texts], .808, .035)


def test_tapping_clear_itself_stays_blocked():
    with pytest.raises(Blocked):
        check_tap([CLEAR, TEMPS], .14, .299)
