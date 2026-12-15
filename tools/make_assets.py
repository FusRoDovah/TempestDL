"""Generates the notification sounds and the application icon."""

import math
import struct
import wave
from pathlib import Path

from PIL import Image, ImageDraw

UI = Path(__file__).resolve().parent.parent / "tempestdl" / "ui"
RATE = 44_100


def tone(samples, start, freq, length, volume=0.3, decay=6.0, partials=((1, 1.0),)):
    first = int(start * RATE)
    count = int(length * RATE)
    samples.extend([0.0] * max(0, first + count - len(samples)))
    for i in range(count):
        t = i / RATE
        envelope = min(1.0, t / 0.005) * math.exp(-decay * t) * min(1.0, (count - i) / (0.02 * RATE))
        samples[first + i] += volume * envelope * sum(
            level * math.sin(2 * math.pi * freq * ratio * t) for ratio, level in partials)


def save(name, samples):
    with wave.open(str(UI / "sounds" / name), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", ""))
        file.writeframes(b"".join(
            struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples))


def sounds():
    bell = ((1, 1.0), (2.76, 0.35), (5.4, 0.12))
    chime, ping, pulse = [], [], []
    for index, freq in enumerate((659.3, 880.0, 1318.5)):
        tone(chime, index * 0.13, freq, 1.1, 0.26, 4.5, bell)
    tone(ping, 0, 1760, 0.7, 0.4, 8, ((1, 1.0), (2, 0.2)))
    for index in range(3):
        tone(pulse, index * 0.19, 220 * (1 + index * 0.25), 0.4, 0.4, 9, ((1, 1.0), (2, 0.5), (3, 0.2)))
    save("rimuru_chime.wav", chime)
    save("great_sage_ping.wav", ping)
    save("magicule_pulse.wav", pulse)


def bezier(*points):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points
    for step in range(41):
        t = step / 40
        u = 1 - t
        yield (u**3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t**3 * x3,
               u**3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t**3 * y3)


def icon():
    """The slime from the header, on the dark surface colour."""
    scale = 32  # the header drawing uses a 32 unit grid
    image = Image.new("RGBA", (32 * scale, 32 * scale))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, 32 * scale - 1, 32 * scale - 1), 7 * scale, "#0D1516")
    curves = (((4, 21), (3, 14), (9, 7), (16, 7)), ((16, 7), (23, 7), (29, 14), (28, 21)),
              ((28, 21), (27, 26), (22, 27), (16, 27)), ((16, 27), (10, 27), (5, 26), (4, 21)))
    body = [(x * scale, y * scale) for curve in curves for x, y in bezier(*curve)]
    draw.polygon(body, "#0B4A52")
    draw.line(body + body[:2], "#00E5FF", int(2 * scale), joint="curve")
    for left in (10.5, 17.5):
        eye = bezier((left, 17.5), (left + 1.2, 16), (left + 2.8, 16), (left + 4, 17.5))
        draw.line([(x * scale, y * scale) for x, y in eye], "#00E5FF", int(2 * scale), joint="curve")
    image.resize((256, 256), Image.LANCZOS).save(
        UI / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


if __name__ == "__main__":
    sounds()
    icon()
