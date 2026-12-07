"""Show the Live parameter you are changing on a small display over USB serial.

No MIDI is read: whatever controller moves a parameter (knob, fader, button, MIDI-mapped or not),
the script sees the parameter change in Live and works out which one you are touching:
  * every device parameter, rack macro, chain volume / on-off and track volume / on-off in the set
    is watched;
  * every fast tick (~10 ms, Live.Base.Timer; Live's 100 ms display tick if the timer is missing)
    the changes of that tick are collapsed:
      - a rack macro hides the controls inside its rack (what it drives); two or more macros at
        once (a clip envelope, a snapshot) are ignored;
      - the same parameter in sibling chains of one rack (one knob mapped to Drive on three
        organs) counts once: the instance in the chain the chain selector points at is shown;
  * exactly one change left -> show it. Several in one top-level chain (one knob mapped to a few
    things, e.g. EQ Low + High) -> the chain selector if it is among them, else the outermost.
    Changes spread over chains / tracks (clips, automation) are ignored.

Serial lines (UTF-8, tab-separated, 115200 baud):
    P <context> <name> <value text> [<0..1000>]   a parameter (no level: a switch or a list value)
    S play <playing scene> <cursor scene>         clips of a scene play; the cursor scene only when
                                                  the cursor stands on another scene
    S cursor <selected scene>                     nothing plays: the scene under the cursor
    S off                                         Live closes the script
    T <playing 0/1> <beat 1..n> <beats per bar>   transport
S and T are re-sent every KEEPALIVE_S seconds, so a display that restarts catches up, and one that
hears nothing for longer knows Live is gone.
"""
import glob
import json
import os
import time
import weakref

from _Framework.ControlSurface import ControlSurface

try:
    import termios
except ImportError:          # Live's embedded Python may not have it; then stty sets the port
    termios = None

try:
    from Live.Base import Timer          # Live 12: a main-thread timer (Ableton's Move script uses it)
except ImportError:
    Timer = None

# Settings: defaults here, overridden by config.json next to this file (see config.example.json).
# Read once when Live loads the script: after editing config.json, restart Live (or pick the control
# surface again in Settings > Link, Tempo & MIDI).
DEFAULTS = {
    # serial port of the display; "" = the first port matching serial_globs (in this order)
    'serial_port': '',
    'serial_globs': ['/dev/cu.usbserial*', '/dev/cu.wchusbserial*', '/dev/cu.SLAB_USBtoUART*',
                     '/dev/cu.usbmodem*'],
    'baud': 115200,
    # also select the device in Live's Device View when its parameter changes
    'focus_device': False,
    # log shown / ignored changes to Live's Log.txt
    'debug': False,
    # rack macros whose name ends like this are buttons (0 / 127): shown as an ON / OFF switch
    'toggle_macro_suffixes': [' On'],
    # A controller mapped with a smaller range than the parameter's own (Live's MIDI-map Min / Max,
    # which the API can't read): the display bar runs over this range, so the knob at its end is a
    # full bar. "where" is the chain (or the track) the display shows, "device" the device name
    # (null for track / chain mixer parameters); min / max in the parameter's own units, a "-6 dB"
    # string for volumes, left out = the parameter's own end.
    'display_range': [],
}
RETRY_S = 3.0                # look for the display again every 3 s while it is not connected
KEEPALIVE_S = 2.0            # re-send S and T this often
FAST_TICK_MS = 10            # Live.Base.Timer interval
MAX_SAME_PLACE = 4           # up to this many changes inside one chain still count as one knob
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')


def load_config():
    """DEFAULTS updated with config.json; returns (config, error text or None)."""
    cfg = dict(DEFAULTS)
    if not os.path.exists(CONFIG_FILE):
        return cfg, None
    try:
        with open(CONFIG_FILE, encoding='utf-8') as f:
            user = json.load(f)
        unknown = sorted(set(user) - set(DEFAULTS) - {'_comment'})
        cfg.update((k, v) for k, v in user.items() if k in DEFAULTS)
        return cfg, ('unknown keys %s' % ', '.join(unknown)) if unknown else None
    except Exception as e:                         # a typo in config.json must not stop Live
        return dict(DEFAULTS), 'config.json ignored: %s' % e


def range_table(entries):
    """display_range list -> {(where, device, param): (min, max)}."""
    table = {}
    for e in entries:
        table[(e.get('where'), e.get('device'), e.get('param'))] = (e.get('min'), e.get('max'))
    return table


class Watch(object):
    """One watched parameter and where it lives (Live objects as found by the scan)."""

    def __init__(self, param, track, racks, device, chain=None, kind='device', role=None):
        self.param = param        # Live.DeviceParameter
        self.track = track        # Live.Track
        self.racks = racks        # [(rack, chain), ...] from the track down to the device
        self.device = device      # owning device (rack for macros / chain mixer), None for track mixer
        self.chain = chain        # for chain-mixer parameters
        self.kind = kind          # 'device' | 'macro' | 'selector' | 'chain' | 'track'
        self.role = role          # 'Volume' / 'On' for mixer parameters

    def nearest_rack(self):
        return self.racks[-1] if self.racks else (None, None)

    def inside(self, rack):
        # Live hands out a new Python wrapper on every access: compare with ==, never with `is`
        return (self.device is not None and self.device == rack) or any(r == rack for r, _ in self.racks)


class LaunchControlESP(ControlSurface):

    def __init__(self, c_instance):
        ControlSurface.__init__(self, c_instance)
        with self.component_guard():
            self._cfg, problem = load_config()
            self._ranges = range_table(self._cfg['display_range'])
            self._watches = {}            # id(param) -> Watch
            self._listeners = []          # (subject, remove-method name, callback)
            self._changed = []            # Watch objects changed since the last tick
            self._rescan_needed = True
            self._scene_sent = None
            self._beat_sent = None
            self._keepalive_at = 0.0
            self._play_scene = -1
            self._prev_tops = set()
            self._db_cache = {}
            self._last_focus = None
            self._fd = None
            self._retry_at = 0.0
            self._resync = False           # a line was cut short: start the next one on a new line
            self._timer = None
            self._timer_stats = [time.time(), 0, False]
            self._start_timer()
            self.log_message('LaunchControlESP: loaded (termios %s, timer %s, %d display ranges)' % (
                'yes' if termios else 'no', 'yes' if self._timer else 'no', len(self._ranges)))
            if problem:
                self.log_message('LaunchControlESP: %s' % problem)

    # ------------------------------------------------------------------ Live callbacks
    def disconnect(self):
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self._clear_listeners()
        self._write('S', 'off')
        self._close_serial()
        ControlSurface.disconnect(self)

    def update_display(self):
        ControlSurface.update_display(self)
        if self._rescan_needed:
            self._rescan_needed = False
            self._rescan()
        self._serial_tick()
        if self._timer is None:
            self._tick()

    def _start_timer(self):
        if Timer is None:
            return
        ref = weakref.ref(self)

        def fast_tick():
            me = ref()
            if me is not None:
                me._timer_tick()
        try:
            self._timer = Timer(callback=fast_tick, interval=FAST_TICK_MS, repeat=True)
            self._timer.start()
        except Exception as e:
            self._timer = None
            self.log_message('LaunchControlESP: no fast timer (%s), using the 100 ms display tick' % e)

    def _timer_tick(self):
        stats = self._timer_stats                        # log the real rate once, after 3 s
        stats[1] += 1
        if not stats[2] and time.time() - stats[0] >= 3.0:
            stats[2] = True
            self.log_message('LaunchControlESP: fast tick %.0f/s' % (stats[1] / (time.time() - stats[0])))
        try:
            self._tick()
        except Exception as e:                           # never let an error stop the timer
            self.log_message('LaunchControlESP: tick failed: %s' % e)

    def _tick(self):
        if self._rescan_needed:                          # its listeners would point at old objects
            return
        if self._changed:
            changed, self._changed = self._changed, []
            self._handle(changed)
        force = time.time() >= self._keepalive_at
        if force:
            self._keepalive_at = time.time() + KEEPALIVE_S
        self._send_scene(force)
        self._send_beat(force)

    # ------------------------------------------------------------------ watching
    def _listen(self, subject, add, remove, cb):
        getattr(subject, add)(cb)
        self._listeners.append((subject, remove, cb))

    def _clear_listeners(self):
        for subject, remove, cb in self._listeners:
            try:
                getattr(subject, remove)(cb)
            except Exception:
                pass                       # the object is already gone
        self._listeners = []
        self._watches = {}
        self._changed = []

    def _structure_changed(self):
        self._rescan_needed = True

    def _rescan(self):
        self._clear_listeners()
        self._db_cache = {}
        song = self.song()
        self._listen(song, 'add_tracks_listener', 'remove_tracks_listener', self._structure_changed)
        self._listen(song, 'add_return_tracks_listener', 'remove_return_tracks_listener', self._structure_changed)
        for track in list(song.tracks) + list(song.return_tracks) + [song.master_track]:
            mixer = track.mixer_device
            self._watch(Watch(mixer.volume, track, [], None, kind='track', role='Volume'))
            if hasattr(mixer, 'track_activator'):
                self._watch(Watch(mixer.track_activator, track, [], None, kind='track', role='On'))
            self._listen(track, 'add_devices_listener', 'remove_devices_listener', self._structure_changed)
            self._scan_devices(track, track.devices, [])
        self.log_message('LaunchControlESP: watching %d parameters' % len(self._watches))

    def _scan_devices(self, track, devices, racks):
        for device in devices:
            is_rack = device.can_have_chains
            for p in device.parameters:
                if not is_rack:
                    kind = 'device'
                elif p.name == 'Chain Selector':
                    kind = 'selector'
                elif p.name == 'Device On':
                    kind = 'device'
                else:
                    kind = 'macro'
                self._watch(Watch(p, track, racks, device, kind=kind))
            if is_rack:
                self._listen(device, 'add_chains_listener', 'remove_chains_listener', self._structure_changed)
                for chain in device.chains:
                    here = racks + [(device, chain)]
                    m = chain.mixer_device
                    self._watch(Watch(m.volume, track, here, device, chain, kind='chain', role='Volume'))
                    self._watch(Watch(m.chain_activator, track, here, device, chain, kind='chain', role='On'))
                    self._listen(chain, 'add_devices_listener', 'remove_devices_listener', self._structure_changed)
                    self._scan_devices(track, chain.devices, here)

    def _watch(self, w):
        def changed(w=w):
            self._changed.append(w)
        self._watches[id(w.param)] = w
        self._listen(w.param, 'add_value_listener', 'remove_value_listener', changed)

    # ------------------------------------------------------------------ deciding
    def _handle(self, changed):
        seen, uniq = set(), []
        for w in changed:
            if id(w.param) not in seen:
                seen.add(id(w.param))
                uniq.append(w)
        macros = [w for w in uniq if w.kind == 'macro']
        if len(macros) > 1:                               # two faders at once, or a clip / snapshot
            self._ignored(uniq)
            return
        if macros:                                        # a macro hides the controls inside its rack
            m = macros[0]
            uniq = [w for w in uniq if w is m or not w.inside(m.device)]
        # the same parameter in sibling chains of one rack counts once
        groups = {}
        for w in uniq:
            rack, chain = w.nearest_rack()
            if w.kind == 'device' and rack is not None:
                key = (id(rack), w.device.class_name, w.param.name)
            else:
                key = (id(w.param),)
            groups.setdefault(key, []).append(w)
        picks = [self._prefer_playing(ws) for ws in groups.values()]
        if len(picks) == 1:
            self._show(picks[0])
            return
        # one knob mapped to several things in one place (Tone = EQ Low + High, Space = a reverb +
        # an instrument's own reverb): all inside the same top-level chain of one track. A preset
        # clip (selector + a few settings) shows the selector; otherwise the outermost one is shown.
        places = {(id(w.track), id(w.racks[0][1]) if w.racks else None) for w in picks}
        if len(places) == 1 and len(picks) <= MAX_SAME_PLACE:
            selector = next((w for w in picks if w.kind == 'selector'), None)
            if selector is not None:
                self._show(selector)
                return
            picks.sort(key=lambda w: len(w.racks))
            first = picks[0]
            if all(w.device == first.device for w in picks) and first.device is not None:
                first = Watch(first.param, first.track, first.racks, first.device, first.chain,
                              first.kind, role=first.device.name)          # e.g. "EQ Three"
            self._show(first)
            return
        self._ignored(picks)

    def _ignored(self, ws):
        if self._cfg['debug']:
            self.log_message('LaunchControlESP: ignored %d changes: %s' % (len(ws), ', '.join(
                '%s/%s' % (self._context(w), w.param.name) for w in ws[:8])))

    def _active_chain(self, rack):
        """The chain the rack's chain selector points at (zones assumed equal, as in the presets racks)."""
        sel = next((p for p in rack.parameters if p.name == 'Chain Selector'), None)
        chains = list(rack.chains)
        if sel is None or not chains:
            return None
        span = (sel.max - sel.min + 1) / float(len(chains))
        return chains[min(len(chains) - 1, int((sel.value - sel.min) / span))]

    def _prefer_playing(self, ws):
        if len(ws) == 1:
            return ws[0]
        rack, _ = ws[0].nearest_rack()
        active = self._active_chain(rack)
        return next((w for w in ws if active is not None and w.nearest_rack()[1] == active), ws[0])

    # ------------------------------------------------------------------ showing
    def _show(self, w):
        if self._cfg['debug']:
            self.log_message('LaunchControlESP: show %s / %s = %s' % (self._context(w), w.param.name, self._value_text(w)))
        target = (id(w.track), id(w.device), id(w.chain))
        if self._cfg['focus_device'] and target != self._last_focus:
            self._last_focus = target
            try:
                self._focus(w)
            except Exception as e:                       # never let the UI break the set
                self.log_message('LaunchControlESP: focus failed: %s' % e)
        self._send_param(w)

    def _focus(self, w):
        song, app = self.song(), self.application()
        song.view.selected_track = w.track
        for rack, chain in w.racks:                      # open the way down to the device
            rack.view.selected_chain = chain
        if w.device is not None:
            self._make_visible(w)
            song.view.select_device(w.device)
            app.view.show_view('Detail/DeviceChain')

    def _make_visible(self, w):
        """Live does not scroll a nested chain to the selected device, so fold what stands in front of it.

        On every level from the track down, the devices before the one on the way to the target are
        collapsed and the one on the way is expanded (devices after it are left as they are).
        """
        levels, devices = [], w.track.devices
        for rack, chain in w.racks:
            levels.append((devices, rack))
            devices = chain.devices
        if w.kind != 'chain':                            # for chain volume / on the rack itself is the target
            levels.append((devices, w.device))
        for devices, target in levels:
            for d in devices:
                try:
                    if d == target:
                        if d.view.is_collapsed:
                            d.view.is_collapsed = False
                        if d.can_have_chains and not d.view.is_showing_chain_devices:
                            d.view.is_showing_chain_devices = True
                        break
                    if not d.view.is_collapsed:
                        d.view.is_collapsed = True
                except Exception as e:
                    self.log_message('LaunchControlESP: fold %s: %s' % (d.name, e))

    def _context(self, w):
        if w.kind == 'track':
            return w.track.name
        if w.kind == 'chain':
            return w.chain.name
        if w.kind == 'macro':
            return w.param.name                                # the macro name: what the fader drives
        if w.kind == 'selector':
            return w.device.name
        rack, chain = w.nearest_rack()
        where = chain.name if chain is not None else w.track.name
        return '%s / %s' % (where, w.device.name)          # "Piano / Delay"

    def _value_text(self, w):
        p = w.param
        if w.kind == 'selector':
            chain = self._active_chain(w.device)
            if chain is not None:
                return chain.name
        if self._is_toggle(w):
            return 'ON' if p.value > p.min else 'OFF'
        try:
            return p.str_for_value(p.value)
        except Exception:
            return str(p)

    def _is_toggle(self, w):
        p = w.param
        if w.kind == 'macro' and any(p.name.endswith(s) for s in self._cfg['toggle_macro_suffixes']):
            return True
        return w.role == 'On' or p.name == 'Device On' or (p.is_quantized and p.max - p.min == 1)

    def _display_range(self, w):
        p = w.param
        device = w.device.name if w.device is not None else None
        _, chain = w.nearest_rack()
        where = chain.name if chain is not None else w.track.name      # same "where" as the display shows
        r = self._ranges.get((where, device, p.name))
        if not r:
            return p.min, p.max
        return self._range_end(p, r[0], p.min), self._range_end(p, r[1], p.max)

    def _range_end(self, p, end, default):
        if end is None:
            return default
        if isinstance(end, str):                                  # '-6 dB': find the fader position
            return self._value_for_db(p, float(end.split()[0]))
        return end

    def _value_for_db(self, p, db):
        """Fader position whose text is `db` dB (bisection over str_for_value; cache cleared on rescan)."""
        key = (id(p), db)
        if key not in self._db_cache:
            def db_at(v):
                text = p.str_for_value(v).replace('dB', '').strip()
                try:
                    return float(text)
                except ValueError:
                    return -1000.0                                # "-inf"
            lo, hi = p.min, p.max
            for _ in range(40):
                mid = (lo + hi) / 2.0
                if db_at(mid) < db:
                    lo = mid
                else:
                    hi = mid
            self._db_cache[key] = hi
        return self._db_cache[key]

    def _send_param(self, w):
        p = w.param
        name = w.role or p.name
        if w.kind == 'macro':
            name = w.device.name                               # the rack name goes to the small line
        if p.name == 'Device On':
            name = 'On / Off'
        if self._is_toggle(w) or p.is_quantized:                 # switches and lists: no level bar
            self._write('P', self._context(w), name, self._value_text(w))
            return
        lo, hi = self._display_range(w)
        level = int(round(1000 * (p.value - lo) / ((hi - lo) or 1.0)))
        level = max(0, min(1000, level))
        self._write('P', self._context(w), name, self._value_text(w), str(level))

    # ------------------------------------------------------------------ scene and transport
    def _playing_scene(self):
        """Index of the scene whose clips play: the one with the most playing clips.

        A scene that newly reaches the top wins a tie; while a tie lasts, the shown one stays.
        """
        counts = {}
        for track in self.song().tracks:
            i = getattr(track, 'playing_slot_index', -1)
            if i is not None and i >= 0:
                counts[i] = counts.get(i, 0) + 1
        if not counts:
            self._play_scene, self._prev_tops = -1, set()
            return -1
        best = max(counts.values())
        tops = set(i for i, n in counts.items() if n == best)
        new = tops - self._prev_tops
        if new:
            self._play_scene = max(new)
        elif self._play_scene not in tops:
            self._play_scene = max(tops)
        self._prev_tops = tops
        return self._play_scene

    @staticmethod
    def _scene_name(scenes, i):
        return scenes[i].name or str(i + 1)                  # Live shows unnamed scenes by number

    def _send_scene(self, force=False):
        song = self.song()
        scenes = list(song.scenes)
        selected = song.view.selected_scene
        sel = next((i for i, s in enumerate(scenes) if s == selected), -1)
        playing = self._playing_scene()
        if 0 <= playing < len(scenes):
            cursor = self._scene_name(scenes, sel) if sel >= 0 and sel != playing else ''
            msg = ('S', 'play', self._scene_name(scenes, playing), cursor)
        elif sel >= 0:
            msg = ('S', 'cursor', self._scene_name(scenes, sel), '')
        else:
            return
        if force or msg != self._scene_sent:
            if self._write(*msg):
                self._scene_sent = msg

    def _send_beat(self, force=False):
        song = self.song()
        if song.is_playing:
            beat = song.get_current_beats_song_time().beats
            msg = ('T', '1', str(beat), str(song.signature_numerator))
        else:
            msg = ('T', '0', '0', str(song.signature_numerator))
        if force or msg != self._beat_sent:
            if self._write(*msg):
                self._beat_sent = msg

    # ------------------------------------------------------------------ serial
    def _find_port(self):
        if self._cfg['serial_port']:
            return self._cfg['serial_port'] if os.path.exists(self._cfg['serial_port']) else None
        for pattern in self._cfg['serial_globs']:            # in order of preference
            ports = sorted(glob.glob(pattern))
            if ports:
                return ports[0]
        return None

    def _serial_tick(self):
        if self._fd is not None or time.time() < self._retry_at:
            return
        self._retry_at = time.time() + RETRY_S
        port = self._find_port()
        if port is None:
            return
        try:
            fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            if termios:
                a = termios.tcgetattr(fd)
                a[0] = 0                                             # iflag: raw
                a[1] = 0                                             # oflag: raw
                a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL  # cflag: 8N1
                a[3] = 0                                             # lflag: raw
                speed = getattr(termios, 'B%d' % self._cfg['baud'])
                a[4] = a[5] = speed
                termios.tcsetattr(fd, termios.TCSANOW, a)
            else:
                # Live's Python has no termios: set the port with stty while our descriptor keeps it open
                rc = os.system("/bin/stty -f '%s' %d raw -echo clocal cs8 -cstopb -parenb" % (port, self._cfg['baud']))
                if rc != 0:
                    self.log_message('LaunchControlESP: stty %d -> %s' % (self._cfg['baud'], rc))
            self._fd = fd
            self._keepalive_at = 0.0                                 # send S and T right away
            self._resync = False
            self.log_message('LaunchControlESP: display on %s' % port)
        except Exception as e:
            self.log_message('LaunchControlESP: cannot open %s: %s' % (port, e))

    def _write(self, *fields):
        """Send one line; True if all of it went out."""
        if self._fd is None:
            return False
        line = '\t'.join(f.replace('\t', ' ').replace('\n', ' ') for f in fields) + '\n'
        data = line.encode('utf-8')
        if self._resync:
            data = b'\n' + data                                      # end the line that was cut short
        try:
            n = os.write(self._fd, data)
        except BlockingIOError:
            return False                                             # display busy: drop this one
        except OSError as e:
            self.log_message('LaunchControlESP: display gone: %s' % e)
            self._close_serial()
            return False
        self._resync = n < len(data)
        return not self._resync

    def _close_serial(self):
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
