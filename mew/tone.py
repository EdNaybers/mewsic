"""Tone controls: a ten-band equalizer. Switched off it is not in the way of the sound at all (player.py builds without it).

What a band adds needs room above the loudest moment of a track, or it would be cut off there, which is heard as
distortion. So boost() says how much louder a setting can make any note, and the plan for a track's level (loudness.plan)
leaves that much room: nothing where leveling has turned the track down that far already, otherwise a little less volume."""
import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gst

BANDS = ("29", "59", "119", "237", "474", "947", "1.9k", "3.8k", "7.5k", "15k")        # Hz: the element's own ten
MOST = 12.0             # dB, up and down
PRESETS = (("Flat", (0,) * 10, "Every band in the middle"),
           ("More bass", (6, 5, 4, 2, 0, 0, 0, 0, 0, 0), "Fuller lows"),
           ("Less bass", (-7, -6, -4, -2, 0, 0, 0, 0, 0, 0), "For a room or a desk that booms"),
           ("More treble", (0, 0, 0, 0, 0, 0, 1, 3, 5, 6), "Brighter: cymbals, strings, breath"),
           ("Softer treble", (0, 0, 0, 0, 0, 0, -1, -3, -5, -6), "Takes the edge off harsh recordings"),
           ("Warm", (2, 3, 3, 2, 1, 0, -1, -2, -3, -3), "A little more low, a little less high"),
           ("Voices", (-4, -3, -1, 0, 2, 3, 3, 2, 0, -1), "Singing and speech come forward"),
           ("Quiet listening", (5, 4, 2, 0, -1, -1, 0, 1, 3, 4), "Lows and highs the ear loses at low volume"))


def there():
    return Gst.ElementFactory.find("equalizer-10bands") is not None


def bands(settings):
    b = settings.get("tone_bands")
    return [max(-MOST, min(MOST, float(x))) for x in b] if isinstance(b, list) and len(b) == 10 else [0.0] * 10


def on(settings):
    return bool(settings.get("tone_on")) and there()


def boost(b):
    """How many dB louder these ten bands can make a note, at most. Neighbors overlap and add up, and the lowest band (a shelf)
    also lifts what is just above it, whichever way it is set. Fitted to the element's measured response, a little to
    the safe side (tests: t_tone)."""
    p = [max(0.0, x) for x in b] + [0.0, 0.0]
    most, bump = 0.0, 0.24 * abs(b[0])
    for i, x in enumerate(b):
        if x > 0 or (i == 1 and b[0] < 0):
            most = max(most, p[i] + 0.3 * ((p[i - 1] if i else 0) + p[i + 1]) + 0.12 * ((p[i - 2] if i > 1 else 0) + p[i + 2]) + (bump if (i == 0 and x > 0) or (i == 1 and b[0] < 0) else 0))
    return round(most, 2)


def room(settings):
    """The room the tone controls need above a track's loudest moment, in dB. 0 while they are off."""
    return boost(bands(settings)) if on(settings) else 0.0
