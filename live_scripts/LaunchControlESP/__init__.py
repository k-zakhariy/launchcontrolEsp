"""LaunchControlESP: a Live control surface without MIDI ports that shows the parameter you are changing.

Pick the Control Surface "LaunchControlESP" (Input / Output: None) in Live's Settings > Link, Tempo &
MIDI. When a single parameter changes (a knob, fader or button on any controller), its name and value
go out over USB serial to the display, together with the playing scene and the beat.
See launchcontrol_esp.py; settings in config.json (config.example.json).
"""
from .launchcontrol_esp import LaunchControlESP


def create_instance(c_instance):
    return LaunchControlESP(c_instance)
