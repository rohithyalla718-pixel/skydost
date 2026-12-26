"""SkyDost avatar ported as-is from skydost-rc29-merged into RC44
(only RC44 Dock hooks grafted: v253 toggle/stop, numbered choices,
voice meter, agent_step/v253 events). RC29 merged presentation layer (RC25 working model + RC28 UI). No automation or provider access.

Design system (psychological colour, minimal effects):
  deep navy/indigo  focus + trust, low glare for long work sessions
  warm cream        comfort; matches the character's hood
  burgundy          SkyDost identity; draws attention without alarm
  teal/cyan         calm action: listening / working
  amber             caution only: approval / question
  soft green        success
  soft coral        error (never harsh flashing red)
Colour is never the only signal: every state also has an icon + word.
Every animation is driven by a real runner/UI event; there is no fake
thinking loop, no invented step count and no fake microphone level
(the listening ring is a state cue, not a voice waveform). Lines are
CONTINUOUS with gradient shades (user direction): ring and screen
line never dash or break. RC27: smaller Muse size, static glowing
neon frame (no running/travelling line), no ring (variant B).
RC28 (user video): NO turning animation; pose changes are a clean
single-pose settle-swap (never two ghost characters), and the body
up/down movement is slow asymmetric breathing with a smooth human
feel, minimal and precisely controlled.
A small context pill names the real task step (Opening YouTube… ->
YouTube opened) from real runner events only.
"""
from functools import lru_cache
from math import pi, sin, cos, exp, floor
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

KEY = '#010203'            # Windows transparent-colour key
VERSION_LABEL = 'RC44'
WORK = 'SkyDost is Working.........'
MENU = ('Stop', 'Export log', 'Settings', 'Quit')
N = 72                     # cached animation phases per cycle

PALETTE = {
    'navy': '#141b31', 'indigo': '#232f52', 'plate': '#171e33',
    'plate_top': '#1f2947', 'cream': '#f6ead8', 'muted': '#b9c4dc',
    'burgundy': '#8e2438', 'teal': '#00ffc8', 'blue': '#00cfff',
    'amber': '#ffb300', 'green': '#39ff88', 'coral': '#ff5a4e',
    'ink': '#10162a',
}
PLATE = PALETTE['plate']

# state -> (icon+word label, accent colour, takeover-frame colour or None)
STATE_STYLE = {
    'Rest':      ('● Ready',            PALETTE['teal'],  None),
    'Listening': ('● Listening…',       PALETTE['blue'],  '#00a3ff'),
    'Working':   ('◐ Working…',         PALETTE['teal'],  '#00c2ff'),
    'Success':   ('✓ Done',             PALETTE['green'], '#38bdf8'),
    'Question':  ('? Your choice',      PALETTE['amber'], '#3b82f6'),
    'Failed':    ('! Needs attention',  PALETTE['coral'], '#5b8cff'),
}
TRANSIENT = {'Success': 2.5, 'Failed': 2.5}   # outcome + context pill, then Rest
PILL_LABEL = {'Rest': '● SkyDost Ready', 'Listening': '● Listening…',
              'Working': '◐ Working…', 'Success': '✓ Done',
              'Question': '? Your choice', 'Failed': '! Attention'}


def state_uses_laptop(state):
    """No work means no laptop: the laptop appears only when work is
    assigned (Working). Every other state uses the no-laptop pose."""
    return state == 'Working'


def _rgb(hex_colour):
    h = hex_colour.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def relative_luminance(hex_colour):
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(hex_colour)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(a, b):
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


class Motion:
    """State machine fed only by real events.

    Rest / Listening / Working come from the runner. Success / Failed are
    brief outcome states from the real result, then settle to Rest.
    Question (approval/clarification) stays amber until the user acts.
    A background 'Rest' refresh never cuts an outcome state short.
    """
    def __init__(self, reduced=False):
        self.state = 'Rest'
        self.since = 0.
        self.stopped = False
        self.reduced = bool(reduced)
        self.until = None

    def set(self, value, now):
        if value not in ('Listening', 'Working'):
            value = 'Rest'
        if self.stopped and value != 'Rest':
            value = 'Rest'
        if value == 'Rest' and (self.state == 'Question' or
                                (self.until is not None and now < self.until)):
            return                      # let the outcome be seen
        if value != self.state:
            self.state, self.since, self.until = value, now, None

    def show(self, outcome_state, now):
        """Real result outcome: 'Success' | 'Question' | 'Failed'."""
        if self.stopped or outcome_state not in STATE_STYLE:
            self.state, self.since, self.until = 'Rest', now, None
            return
        self.state, self.since = outcome_state, now
        self.until = now + TRANSIENT[outcome_state] \
            if outcome_state in TRANSIENT else None

    def expire(self, now):
        if self.until is not None and now >= self.until:
            self.state, self.since, self.until = 'Rest', now, None
            return True
        return False

    def start(self, voice, now):
        self.stopped = False
        self.until = None
        target = 'Listening' if voice else 'Working'
        self.state, self.since = target, now

    def stop(self, now):
        self.stopped = True
        self.state, self.since, self.until = 'Rest', now, None

    def index(self, now):
        if self.reduced:
            return 0
        period = {'Rest': 6.0, 'Listening': 2.4, 'Working': 1.8,
                  'Success': 1.2, 'Question': 3.2, 'Failed': 1.6}[self.state]
        return int((now - self.since) * N / period) % N


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _gradient(size, top, bottom):
    w, h = size
    img = Image.new('RGB', size)
    px = img.load()
    t, b = _rgb(top), _rgb(bottom)
    for y in range(h):
        f = y / max(1, h - 1)
        colour = tuple(round(t[i] + (b[i] - t[i]) * f) for i in range(3))
        for x in range(w):
            px[x, y] = colour
    return img


# -- gaze / blink / typing helpers (pure, headless-testable) -----------------
WORKING_GAZE = (0.55, 0.75)      # down-right at the laptop, never the mouse
TYPING_SEQUENCE = (0, 1, 2, 1)   # arm frames; frame 3 is the blink


def clamp_gaze(gx, gy):
    return (max(-1.0, min(1.0, float(gx))), max(-1.0, min(1.0, float(gy))))


def gaze_from_pointer(px, py, cx, cy):
    """Minimal eye movement: full gaze only ~420px away from the character."""
    return clamp_gaze((px - cx) / 420.0, (py - cy) / 320.0)


def smooth_gaze(prev, target, alpha=0.35):
    """Exponential smoothing so eyes glide, never jump."""
    return clamp_gaze(prev[0] + (target[0] - prev[0]) * alpha,
                      prev[1] + (target[1] - prev[1]) * alpha)


# -- breathing: smooth human feel (RC28 main fix) ---------------------------
# User: no turning animation; body up/down like breathing, smooth human
# feel. One breath: inhale (38%, easeInOut) -> brief hold (8%) -> slower
# exhale (46%, easeOut) -> tiny pause (8%). Period/amplitude vary +-8%
# per breath (deterministic seeded pattern) so it never feels metronome
# robotic. Amplitude <=1.2px logical; chest scale 1.000->1.010 anchored
# at the base via pre-rendered variants; shadow softens inversely.
BREATH_BASE_PERIOD = {'Rest': 4.0, 'Listening': 3.4, 'Working': 3.8,
                      'Success': 3.6, 'Question': 3.6, 'Failed': 3.4}
BREATH_AMPLITUDE = {'Rest': 1.2, 'Listening': 0.85, 'Working': 0.9,
                    'Success': 1.0, 'Question': 0.9, 'Failed': 0.7}
BREATH_INHALE = 0.38
BREATH_HOLD_END = 0.46
BREATH_EXHALE_END = 0.92
BREATH_SCALE_MAX = 1.010
BREATH_LEVELS = (1.000, 1.005, 1.010)   # pre-rendered chest scale steps


def _ease_in_out(t):
    return t * t * (3 - 2 * t)


def _ease_out(t):
    return 1 - (1 - t) ** 3


def breath_shape(phase):
    """Breath fullness 0..1 at cycle phase 0..1 (asymmetric human)."""
    p = phase % 1.0
    if p < BREATH_INHALE:
        return _ease_in_out(p / BREATH_INHALE)
    if p < BREATH_HOLD_END:
        return 1.0
    if p < BREATH_EXHALE_END:
        return 1.0 - _ease_out((p - BREATH_HOLD_END) /
                                (BREATH_EXHALE_END - BREATH_HOLD_END))
    return 0.0


def _breath_variation(breath_number, salt):
    """Deterministic -1..1 variation per breath (seeded, no RNG state)."""
    v = sin((breath_number + 1) * 12.9898 + salt * 78.233) * 43758.5453
    return (v - floor(v)) * 2 - 1


class BreathClock:
    """Stateful breathing phase: advances by real dt, new period and
    amplitude each breath. update() returns fullness 0..1."""

    def __init__(self):
        self.phase = 0.12
        self.breath = 0
        self.period_factor = 1.0
        self.amplitude_factor = 1.0
        self._last = None
        self.value = breath_shape(self.phase)

    def _roll(self):
        self.period_factor = 1 + 0.08 * _breath_variation(self.breath, 1)
        self.amplitude_factor = 1 + 0.08 * _breath_variation(self.breath, 2)

    def update(self, now, state, reduced=False):
        if reduced:
            self._last = now
            self.value = 0.35          # calm mid-breath, static
            return self.value
        if self._last is None:
            self._last = now
            self._roll()
        dt = max(0.0, min(0.25, now - self._last))
        self._last = now
        period = BREATH_BASE_PERIOD.get(state, 4.0) * self.period_factor
        self.phase += dt / period
        while self.phase >= 1.0:
            self.phase -= 1.0
            self.breath += 1
            self._roll()
        self.value = breath_shape(self.phase) * self.amplitude_factor
        return min(1.08, self.value)

    def rise_px(self, state):
        """Body rise in logical px (<= ~1.3 with variation)."""
        return BREATH_AMPLITUDE.get(state, 1.0) * self.value


def breath_level(value):
    """Pre-rendered chest-scale level for a breath fullness value."""
    if value < 0.34:
        return 0
    if value < 0.72:
        return 1
    return 2


def shadow_breath_factor(value):
    """Shadow softens/shrinks slightly as the body rises (inverse)."""
    return 1.0 - 0.12 * max(0.0, min(1.0, value))


class Spring:
    """Critically damped spring: precise smooth control, no overshoot,
    no step jumps (gaze + body parallax + head lag)."""

    def __init__(self, value=0.0, omega=6.0):
        self.x = float(value)
        self.v = 0.0
        self.omega = float(omega)

    def update(self, target, dt):
        if dt <= 0:
            return self.x
        dt = min(dt, 0.1)
        w = self.omega
        # Exact critically-damped integration for a constant target.
        decay = exp(-w * dt)
        delta = self.x - target
        temp = (self.v + w * delta) * dt
        self.x = target + (delta + temp) * decay
        self.v = (self.v - w * temp) * decay
        return self.x


# Organic typing: uneven intervals, never metronome. Frames cycle
# 0,1,2,1 with a 60ms crossfade into the next arm frame.
TYPING_INTERVALS = (0.21, 0.16, 0.26, 0.18)
TYPING_CROSSFADE = 0.06


def typing_key_at(elapsed):
    """Base key for typing at `elapsed` seconds into Working."""
    cycle = sum(TYPING_INTERVALS)
    t = elapsed % cycle
    pos = 0
    while t >= TYPING_INTERVALS[pos]:
        t -= TYPING_INTERVALS[pos]
        pos += 1
    cur = TYPING_SEQUENCE[pos]
    nxt = TYPING_SEQUENCE[(pos + 1) % len(TYPING_SEQUENCE)]
    if TYPING_INTERVALS[pos] - t <= TYPING_CROSSFADE and cur != nxt:
        return ('working_x', min(cur, nxt), max(cur, nxt))
    return ('working', cur)


# Pose change WITHOUT turning animation (user direction): a clean
# settle-swap. Old pose settles down/slightly smaller, the pose swaps
# while settled (ONE pose visible in every frame, never a ghost
# double), new pose settles back up. ~180ms total, eased steps from
# pre-rendered scale variants; no alpha (unreliable on the Windows
# transparent-colour key), no rotation, no blend of two poses.
POSE_SETTLE_MS = 180
POSE_SWAP_MS = 70


def pose_transition_frame(elapsed_ms):
    """(side, settle_level, dy) or None when the swap is finished.
    side 'old' before the swap instant, 'new' after; settle_level
    0 = full size, 1 = 0.985, 2 = 0.97 (pre-rendered variants)."""
    if elapsed_ms < 0:
        return ('old', 0, 0.0)
    if elapsed_ms < 35:
        return ('old', 1, 0.4)
    if elapsed_ms < POSE_SWAP_MS:
        return ('old', 2, 0.8)
    if elapsed_ms < 125:
        return ('new', 2, 0.8)
    if elapsed_ms < POSE_SETTLE_MS:
        return ('new', 1, 0.4)
    return None


def pill_width(text, scale=1.0):
    """Status pill plate width (logical px) sized to its text so the
    tooltip never spills outside the pill. Clamped inside the Dock."""
    return max(88, min(128, round(30 + len(text) * 5.4)))


BADGE_CENTRE = (102, 14)     # close to the head (head edge ~98), RC28
BADGE_RADIUS = 8


def pupil_offset(gaze, max_px=1.8):
    """Pupil travel at display size: at most ~1.8px, inside the glasses."""
    gx, gy = clamp_gaze(*gaze)
    return (gx * max_px, gy * max_px * 0.8)


def working_gaze(index):
    """Focused on the laptop until Done: tiny left-right reading scan."""
    return (WORKING_GAZE[0] + 0.16 * sin(index * 2 * pi / N), WORKING_GAZE[1])


def typing_frame(index):
    """Natural typing cadence: a new arm frame about every 0.15s."""
    return TYPING_SEQUENCE[(index // 6) % len(TYPING_SEQUENCE)]


def blink_due(now, state):
    """Brief natural blink every ~4s (Working) / ~3.8s (idle poses)."""
    if state == 'Working':
        return (now % 4.2) < 0.15
    if state in ('Rest', 'Listening', 'Question', 'Failed'):
        return (now % 3.8) < 0.14
    return False


def blink_phase(now, state):
    """False | 'x' (crossfade) | True (closed): eyelids ease, not snap."""
    if state == 'Working':
        t, closed = now % 4.2, 0.15
    elif state in ('Rest', 'Listening', 'Question', 'Failed'):
        t, closed = now % 3.8, 0.14
    else:
        return False
    if t < 0.05 or closed <= t < closed + 0.05:
        return 'x'
    return t < closed


def typing_base_key(index):
    """Typing frame, crossfading into the next arm frame for the last
    third of each step so hands glide instead of popping."""
    pos = (index // 6) % len(TYPING_SEQUENCE)
    cur = TYPING_SEQUENCE[pos]
    nxt = TYPING_SEQUENCE[(pos + 1) % len(TYPING_SEQUENCE)]
    if index % 6 >= 4 and cur != nxt:
        return ('working_x', min(cur, nxt), max(cur, nxt))
    return ('working', cur)


# Eye centres measured on grid overlays of the source strips (relative).
_EYES = {'idle': ((0.388, 0.326), (0.670, 0.326)),  # inpainted idle strip
         'working': ((0.414, 0.396), (0.631, 0.400))}
# Character placement at logical display size: (width, height, left, top).
# RC26: Muse-character scale (user screenshots: RC25 ~180x260px physical
# was uncomfortable; first-picture reference ~110px, a little larger).
# RC27: a bit smaller than RC26, Muse-character size (user direction).
_PLACE = {'idle': (64, 100, 34.0, 4), 'working': (84, 94, 24.0, 10)}
_PUPIL_R = {'idle': 2.6, 'working': 3.2}
LOGICAL_W, LOGICAL_H = 132, 112     # character area, logical px
RING_BOX = (7, 2, 125, 110)         # ring traces all over the character
RING_ENABLED = False  # RC27 variant flag: False = clean + soft halo (user
                      # leant 'ring vaddu'); True = continuous blue ring
GAZE_BUCKETS_X = (-1.0, -0.5, 0.0, 0.5, 1.0)
GAZE_BUCKETS_Y = (-0.5, 0.0, 0.5)


def gaze_bucket(gaze):
    gx, gy = clamp_gaze(*gaze)
    bx = min(GAZE_BUCKETS_X, key=lambda v: abs(v - gx))
    by = min(GAZE_BUCKETS_Y, key=lambda v: abs(v - gy))
    return (bx, by)


def ring_colour(state):
    # Blue shades family for the lines (user: blue and shades lo kavali);
    # amber/green/coral stay only as small badge/pill accents.
    return {'Rest': '#5d7bab', 'Listening': '#00a3ff', 'Working': '#00c2ff',
            'Question': '#3b82f6', 'Success': '#38bdf8',
            'Failed': '#5b8cff'}[state]


# Gradient shades (user: continuous lines with shades, looks good).
# Stops are interpolated cyclically around the ring / along the screen
# perimeter, so the line is one unbroken shaded loop, never dashed.
# Blue shades: deep blue -> royal blue -> neon sky/cyan-blue -> light
# blue, futuristic neon blue family in every state (Working leans
# cyan-blue but stays blue; no teal/green/violet-dominant lines).
RING_GRADIENTS = {
    'Rest':      ('#44557a', '#7d9cc4', '#5d7bab'),
    'Listening': ('#0026ff', '#0057ff', '#00a3ff', '#7dd7ff'),
    'Working':   ('#0038ff', '#0066ff', '#00c2ff', '#8be9ff'),
    'Question':  ('#1e40af', '#2563eb', '#60a5fa', '#bfdbfe'),
    'Success':   ('#0057ff', '#00a3ff', '#7dd7ff', '#cfeeff'),
    'Failed':    ('#1e3a8a', '#1d4ed8', '#5b8cff', '#93c5fd'),
}
RING_SEGMENTS = 48


def gradient_colour(stops, frac):
    """Cyclic gradient shade at frac (0-1) through the stop colours."""
    stops = tuple(stops)
    if len(stops) == 1:
        return stops[0]
    pos = (frac % 1.0) * len(stops)
    i = int(pos) % len(stops)
    f = pos - int(pos)
    a, b = _rgb(stops[i]), _rgb(stops[(i + 1) % len(stops)])
    return '#%02x%02x%02x' % tuple(round(a[k] + (b[k] - a[k]) * f)
                                   for k in range(3))


def _shade_with_highlight(colour, frac, phase):
    """Brighten the shade near the travelling highlight position.
    The line stays continuous; only its shade brightens as it passes."""
    if phase is None:
        return colour
    dist = abs((frac - phase + 0.5) % 1.0 - 0.5)      # cyclic 0..0.5
    glow = exp(-(dist / 0.09) ** 2)                    # soft highlight
    return blend_colour(colour, '#ffffff', 0.55 * glow)


def ring_segments(state, phase=None, count=RING_SEGMENTS):
    """Continuous gradient ring: `count` solid arc segments covering the
    full 360 degrees with a small overlap (no gaps, no dashes), each
    shaded by the state gradient. phase (0-1) moves a brighter shade
    highlight around the ring; None = static (reduced motion)."""
    stops = RING_GRADIENTS[state]
    step = 360.0 / count
    return [(k * step, step + 0.8,
             _shade_with_highlight(gradient_colour(stops, k / count),
                                   k / count, phase))
            for k in range(count)]


# -- context text: what the task is doing, from REAL events only -----------
# The runner emits queued/status/partial/transcript/commit/result (no
# invented step events). Progress text maps the real command (typed text
# or final transcript) through the same deterministic intent parser the
# assistant uses; completion text comes only from the real result event.
_CONTEXT_LIMIT = 48
_PROVIDER_WORDS = {'gemini', 'groq', 'sarvam', 'openai', 'chatgpt',
                   'whisper', 'provider'}
_SCAFFOLD_WORDS = {'chey', 'cheyyi', 'cheyandi', 'cheyyandi', 'cheyi',
                   'lo', 'ni', 'ki', 'ga', 'mowa', 'bro', 'please',
                   'plz', 'karo', 'karna', 'hai', 'mein'}


def clean_context(text, limit=_CONTEXT_LIMIT):
    """Short clean English for the context pill: provider names and
    Tanglish scaffolding stripped, whitespace collapsed, truncated."""
    words = []
    for word in str(text or '').replace('\n', ' ').split():
        bare = word.strip('.,!?;:"\'()[]').casefold()
        if bare in _PROVIDER_WORDS or bare in _SCAFFOLD_WORDS:
            continue
        if not any(ch.isascii() and ch.isalnum() for ch in word):
            continue                      # drop non-English script tokens
        words.append(word)
    out = ' '.join(words).strip(' .')
    if len(out) > limit:
        out = out[:limit - 1].rstrip() + '…'
    return out


def _display_name(key):
    """Site/app display name from the catalog, else title-cased key."""
    if not key:
        return ''
    try:
        from .catalog import APPS, SITES
        if key in SITES:
            return SITES[key]['name']
        if key in APPS:
            return APPS[key][2]
    except Exception:
        pass
    return str(key).replace('_', ' ').title()


def _quoted(query):
    q = clean_context(query, 30)
    return f' "{q}"' if q else ''


def context_for_command(text):
    """Progress text for a real command, e.g. 'Opening YouTube…'."""
    raw = str(text or '').strip()
    if not raw:
        return 'Analyzing…'
    try:
        from .lang import parse
        intent, _toks = parse(raw)
        kind, args = intent.kind, intent.args or {}
    except Exception:
        kind, args = '', {}
    site = _display_name(args.get('site'))
    app = _display_name(args.get('app'))
    target = site or app or clean_context(args.get('target', ''), 28)
    if kind in ('open_site', 'open_app', 'open_any', 'tab_site',
                'section', 'open_profile', 'settings_section',
                'chrome_profile'):
        name = target or ('Settings' if kind == 'settings_section' else '')
        return f'Opening {name}…' if name else 'Opening…'
    if kind in ('site_search', 'search'):
        where = f'{site} ' if site else ''
        return f'Searching {where}for{_quoted(args.get("query"))}…'.replace(
            'for…', '…')
    if kind == 'click':
        what = clean_context(args.get('target', ''), 26)
        if not what and args.get('n'):
            what = f"{args.get('kind') or 'link'} {args['n']}"
        return f'Clicking {what}…' if what else 'Clicking…'
    if kind == 'scroll':
        return f"Scrolling {args.get('direction') or 'down'}…"
    if kind == 'type_text':
        return 'Typing…'
    if kind == 'music_pause':
        return 'Pausing…'
    if kind in ('play', 'play_nth'):
        return f'Playing{_quoted(args.get("query"))}…'
    if kind == 'music_step':
        return 'Next track…' if (args.get('delta') or 1) > 0 else 'Previous track…'
    if kind in ('close', 'close_site'):
        return f'Closing {target}…' if target else 'Closing…'
    if kind == 'volume':
        op = args.get('op')
        return {'mute': 'Muting…', 'unmute': 'Unmuting…'}.get(
            op, 'Adjusting volume…')
    if kind == 'tab':
        return {'new': 'Opening new tab…', 'close': 'Closing tab…',
                'next': 'Switching tab…', 'prev': 'Switching tab…',
                'reopen': 'Reopening tab…', 'refresh': 'Refreshing page…',
                'back': 'Going back…', 'forward': 'Going forward…',
                'goto': 'Switching tab…',
                'address': 'Opening page…'}.get(args.get('action'),
                                                 'Working on it…')
    if kind == 'settings_wifi':
        return 'Turning Wi-Fi on…' if args.get('on') else 'Turning Wi-Fi off…'
    if kind == 'signin':
        return f'Signing in to {site}…' if site else 'Signing in…'
    if kind == 'draft_message':
        return 'Preparing message…'
    if kind == 'sequence':
        steps = args.get('steps') or []
        return context_for_command(steps[0]) if steps else 'Working on it…'
    if kind == 'screen':
        return 'Looking at the screen…'
    if kind in ('ask', 'chat', 'complaint'):
        return 'Analyzing…'
    cleaned = clean_context(raw, 34)
    return f'Working on {cleaned}…' if cleaned else 'Working on it…'


_COMPLETIONS = (('Opening ', 'opened'), ('Closing ', 'closed'),
                ('Searching ', None), ('Scrolling ', 'Scrolled'),
                ('Clicking ', 'Clicked'), ('Pausing', 'Paused'),
                ('Playing', 'Playing'), ('Typing', 'Typed'),
                ('Muting', 'Muted'), ('Unmuting', 'Unmuted'),
                ('Adjusting volume', 'Volume set'),
                ('Refreshing page', 'Page refreshed'),
                ('Preparing message', 'Message ready'))


def context_for_result(outcome, message, progress=''):
    """Completion text from the REAL result only: done -> 'YouTube
    opened ✓', failed -> 'Something went wrong', question -> choice."""
    msg = str(message or '').strip()
    if msg.startswith(('Stopped', 'Cancelled')):
        return None
    if outcome == 'question':
        return 'Needs your choice'
    if outcome == 'failed':
        return 'Something went wrong'
    first = msg.split('\n')[0].strip()
    if ' is open' in first:
        name = clean_context(first.split(' is open')[0], 34)
        if name:
            return f'{name} opened ✓'
    if first.startswith('Closed '):
        name = clean_context(first[len('Closed '):], 34)
        if name:
            return f'{name} closed ✓'
    for prefix, done_word in _COMPLETIONS:
        if progress.startswith(prefix):
            if prefix == 'Searching ':
                return 'Search done ✓'
            if prefix in ('Opening ', 'Closing '):
                name = progress[len(prefix):].rstrip('…').strip()
                return f'{name} {done_word} ✓' if name else 'Done ✓'
            return f'{done_word} ✓'
    short = clean_context(first, 40)
    return f'{short} ✓' if short and len(first) <= 44 else 'Done ✓'


class ContextTracker:
    """Small context pill state, fed only by real runner events.
    Visible while Listening/Working/Question; Done/failed text stays
    ~2.5s, then hides together with the screen lines."""

    def __init__(self):
        self.text = None
        self.progress = ''
        self.until = None

    def _set(self, text, until=None):
        self.text, self.until = text, until
        return self.text

    def command(self, text):
        """Typed command submitted (real text): show its progress."""
        self.progress = context_for_command(text)
        return self._set(self.progress)

    def listening(self):
        self.progress = ''
        return self._set('Listening…')

    def update(self, kind, data, now):
        data = data or {}
        if kind == 'queued' and data.get('text'):
            return self.command(data['text'])
        if kind == 'status':
            status = data.get('status')
            if status == 'Listening':
                return self.listening()
            if status == 'Working':
                return self._set(self.progress or 'Analyzing…')
            if status == 'Ready' and self.until is None:
                return self._set(None)
        elif kind in ('transcript', 'heard') and data.get('text'):
            self.progress = context_for_command(data['text'])
            return self._set(self.progress)
        elif kind == 'commit':
            return self._set(self.progress or 'Analyzing…')
        elif kind == 'partial':
            return self._set('Listening…')
        elif kind == 'fallback':
            note = str(data.get('text') or '')
            return self._set('Listening…' if 'speak now' in note.casefold()
                             else 'Analyzing…')
        elif kind == 'result':
            text = context_for_result(data.get('outcome'),
                                      data.get('message'), self.progress)
            if text is None:
                return self._set(None)
            until = None if data.get('outcome') == 'question' else now + TRANSIENT['Success']
            return self._set(text, until)
        return self.text

    def expire(self, now):
        if self.until is not None and now >= self.until:
            self.text, self.until, self.progress = None, None, ''
            return True
        return False

    def stop(self):
        self.text, self.until, self.progress = None, None, ''


def dpi_scale(root):
    """Physical/logical pixel ratio (1.0 at 96dpi, 1.25/1.5 on scaled
    Windows displays), clamped 1-2. Rendering at physical size keeps the
    character crisp instead of letting Windows upscale a small bitmap.
    Mock/headless safe: any failure means 1.0."""
    try:
        scale = float(root.winfo_fpixels('1i')) / 96.0
    except Exception:
        return 1.0
    if scale != scale or scale in (float('inf'), float('-inf')):
        return 1.0
    return max(1.0, min(2.0, scale))


def blend_colour(hex_colour, toward, amount):
    """Blend a colour toward another (0-1). Used to soften frame colours
    toward navy so the takeover line glows gently, never neon."""
    a, b = _rgb(hex_colour), _rgb(toward)
    return '#%02x%02x%02x' % tuple(
        round(a[i] + (b[i] - a[i]) * amount) for i in range(3))


def pupil_positions(pose, gaze, dx=0.0, dy=0.0, tilt=0.0, scale=1.0):
    """Display-space pupil centres + radius (physical px when scale>1).
    Pure arithmetic: the Dock moves two canvas ovals; no image work."""
    w, h, left, top = _PLACE[pose]
    ox, oy = pupil_offset(gaze)
    centres = []
    for rx, ry in _EYES[pose]:
        x, y = left + rx * w + ox + dx, top + ry * h + oy + dy
        if tilt:  # rotate around the body centre to match the tilted base
            a = -tilt * pi / 180.0
            cx, cy = LOGICAL_W / 2, 56.0
            x, y = (cx + (x - cx) * cos(a) - (y - cy) * sin(a),
                    cy + (x - cx) * sin(a) + (y - cy) * cos(a))
        centres.append((x * scale, y * scale))
    return centres, _PUPIL_R[pose] * scale


class Sprite:
    """Full-body 3D-style character, sitting cross-legged, depth from a
    ground shadow + warm rim glow + parallax layers. No orb, no plate.

    CLARITY: hi-res source strips (working frame 560px, idle 700px) are
    rendered at PHYSICAL pixel size for the display DPI scale, from a
    3x supersampled scene, LANCZOS + mild unsharp, clean alpha edge
    before the binary transparent-colour key. Crossfade
    intermediates (typing, blink) are pre-rendered so motion is smooth.

    PERFORMANCE (hard requirement): every base frame is pre-rendered ONCE
    at startup. Per tick the Dock only swaps a cached PhotoImage and moves
    canvas ovals — zero Pillow work on the animation path, so animation
    can never delay a command, status, transcript or result. frame()
    composes a still for previews/tests only; the live Dock never calls it."""
    SS = 3

    def __init__(self, scale=1.0):
        import time
        started = time.perf_counter()
        self.scale = max(1.0, min(2.0, float(scale)))
        self.W = round(LOGICAL_W * self.scale)
        self.H = round(LOGICAL_H * self.scale)
        assets = Path(__file__).with_name('assets')
        self.idle = self._strip(assets / 'sky-idle-strip.png', 2)
        self.working = self._strip(assets / 'sky-working-strip.png', 4)
        self._glow = self._blob((400, 400), (246, 214, 170, 52), 64)
        self._teal_glow = self._blob((200, 160), (79, 227, 193, 70), 36)
        self.render_count = 0
        self._char_cache = {}
        self._glow_cache = {}
        scenes = {}
        # RC26 single pupils: baked pupils were inpainted out of the idle
        # asset offline; the ONLY pupils are pre-rendered gaze variants.
        for bx in GAZE_BUCKETS_X:
            for by in GAZE_BUCKETS_Y:
                scenes[('idle_gaze', bx, by)] = self._render_scene(
                    'idle', 0, 0, gaze=(bx, by))
        scenes[('idle', 0, True)] = self._render_scene('idle', 1, 0)
        scenes[('idle_hover',)] = self._render_scene(
            'idle', 0, 0, hover=True, gaze=(0.0, 0.0))
        for frame_idx in range(4):
            scenes[('working', frame_idx)] = self._render_scene(
                'working', frame_idx, 0)
        # Smooth-finish crossfades, blended in RGBA before keying.
        scenes[('idle_xblink',)] = Image.blend(
            scenes[('idle_gaze', 0.0, 0.0)], scenes[('idle', 0, True)], 0.5)
        for a, b in ((0, 1), (1, 2)):
            scenes[('working_x', a, b)] = Image.blend(
                scenes[('working', a)], scenes[('working', b)], 0.5)
        # Pose settle-swap variants (RC28, no turning, no ghost blend):
        # idle/working at 0.985 / 0.97 anchored at the base.
        scenes[('idle_settle', 1)] = self._scaled_scene(
            scenes[('idle_gaze', 0.0, 0.0)], 0.985)
        scenes[('idle_settle', 2)] = self._scaled_scene(
            scenes[('idle_gaze', 0.0, 0.0)], 0.97)
        scenes[('working_settle', 1)] = self._scaled_scene(
            scenes[('working', 0)], 0.985)
        scenes[('working_settle', 2)] = self._scaled_scene(
            scenes[('working', 0)], 0.97)
        self.bases = {key: self._key(scene) for key, scene in scenes.items()}
        # Breathing chest-scale variants (1.005 / 1.010, base-anchored)
        # for every base, pre-rendered once; tick only swaps images.
        self.breath_bases = {}
        for key, scene in scenes.items():
            if any('settle' in str(part) for part in key):
                continue
            for level in (1, 2):
                self.breath_bases[(key, level)] = self._key(
                    scene, factor=BREATH_LEVELS[level])
        self.shadow = self._render_shadow()
        self.shadow_breath = self._render_shadow(soft=True)
        self.halo = self._render_halo()   # no-ring variant soft blue glow
        self.prerender_seconds = time.perf_counter() - started
        self.cache_bytes = sum(im.width * im.height * 3
                               for im in list(self.bases.values())
                               + list(self.breath_bases.values())
                               + [self.shadow, self.shadow_breath])

    @staticmethod
    def _strip(path, count):
        with Image.open(path) as image:
            sheet = image.convert('RGBA')
        fw = sheet.width // count
        return [sheet.crop((i * fw, 0, (i + 1) * fw, sheet.height))
                for i in range(count)]

    @staticmethod
    def _blob(size, colour, blur):
        img = Image.new('RGBA', size, (0, 0, 0, 0))
        ImageDraw.Draw(img).ellipse((blur, blur, size[0] - blur, size[1] - blur),
                                    fill=colour)
        return img.filter(ImageFilter.GaussianBlur(blur))

    def _char(self, pose, frame_idx, tilt):
        key = (pose, frame_idx, tilt)
        if key not in self._char_cache:
            ss = self.SS
            src = (self.working if pose == 'working' else self.idle)[frame_idx]
            w, h, left, top = _PLACE[pose]
            char = src.resize((round(w * ss), round(h * ss)),
                              Image.Resampling.LANCZOS)
            if tilt:
                char = char.rotate(tilt, Image.Resampling.BICUBIC, expand=True)
            self._char_cache[key] = char
        return self._char_cache[key]

    def _render_scene(self, pose, frame_idx, tilt, hover=False, gaze=None):
        self.render_count += 1
        ss = self.SS
        W, H = round(LOGICAL_W * ss), round(LOGICAL_H * ss)
        scene = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        if hover not in self._glow_cache:
            glow = self._glow.point(lambda a: min(255, int(a * 1.6))) \
                if hover else self._glow
            self._glow_cache[hover] = glow.resize(
                (round(112 * ss), round(112 * ss)), Image.Resampling.LANCZOS)
        scene.alpha_composite(self._glow_cache[hover],
                              (round((LOGICAL_W / 2 - 56) * ss),
                               round(-6 * ss)))
        char = self._char(pose, frame_idx, tilt)
        w, h, left, top = _PLACE[pose]
        scene.alpha_composite(char, (round(left * ss), round(top * ss)))
        if gaze is not None:
            # The only pupils: baked into this gaze variant at startup.
            d = ImageDraw.Draw(scene, 'RGBA')
            centres, r = pupil_positions(pose, gaze)
            for cx, cy in centres:
                cx, cy, rr = cx * ss, cy * ss, r * ss
                d.ellipse((cx - rr, cy - rr * 1.08, cx + rr, cy + rr * 1.08),
                          fill=(22, 14, 12, 255))
                hr = rr * 0.38
                d.ellipse((cx - rr * 0.48, cy - rr * 0.62,
                           cx - rr * 0.48 + hr, cy - rr * 0.62 + hr),
                          fill=(255, 255, 255, 255))
        if pose == 'working':
            if 'teal' not in self._glow_cache:
                self._glow_cache['teal'] = self._teal_glow.resize(
                    (round(56 * ss), round(42 * ss)),
                    Image.Resampling.LANCZOS)
            scene.alpha_composite(self._glow_cache['teal'],
                                  (round(74 * ss), round(64 * ss)))
        return scene

    @staticmethod
    def _scaled_scene(scene, factor):
        """Scale a scene anchored at the base centre (feet stay put,
        chest/head rise) — breathing and settle variants."""
        if factor == 1.0:
            return scene
        w = round(scene.width * factor)
        h = round(scene.height * factor)
        scaled = scene.resize((w, h), Image.Resampling.LANCZOS)
        out = Image.new('RGBA', scene.size, (0, 0, 0, 0))
        anchor_x = scene.width // 2
        anchor_y = round(scene.height * 0.93)
        out.alpha_composite(scaled, (round(anchor_x - w / 2),
                                     round(anchor_y - h * 0.93)))
        return out

    def _render_shadow(self, soft=False):
        self.render_count += 1
        ss = self.SS
        scene = Image.new('RGBA', (round(LOGICAL_W * ss),
                                   round(LOGICAL_H * ss)), (0, 0, 0, 0))
        blob = self._blob((360, 56), (4, 7, 18, 120 if soft else 165), 15)
        blob = blob.resize((round((84 if soft else 92) * ss), round(15 * ss)),
                           Image.Resampling.LANCZOS)
        scene.alpha_composite(blob, (round((LOGICAL_W / 2 - (42 if soft else 46)) * ss),
                                     round(97 * ss)))
        return self._key(scene)

    def _render_halo(self):
        """Soft blue glow halo behind the character (no-ring variant):
        radial blue shades, subtle at rest, no hard edge."""
        self.render_count += 1
        ss = self.SS
        scene = Image.new('RGBA', (round(LOGICAL_W * ss),
                                   round(LOGICAL_H * ss)), (0, 0, 0, 0))
        blob = self._blob((400, 400), (0, 110, 255, 150), 70)
        blob = blob.resize((round(124 * ss), round(108 * ss)),
                           Image.Resampling.LANCZOS)
        scene.alpha_composite(blob, (round(4 * ss), round(0 * ss)))
        return self._key(scene)

    def _key(self, scene, factor=1.0):
        """Downscale supersampled scene to physical size, mild unsharp,
        then binary alpha key at a tuned threshold: smooth edge, no
        dotted fringe on dark or light desktops (inspected enlarged).
        factor scales anchored at the base (breathing variants)."""
        small = scene.resize((self.W, self.H), Image.Resampling.LANCZOS)
        if factor != 1.0:
            w = round(self.W * factor)
            h = round(self.H * factor)
            scaled = small.resize((w, h), Image.Resampling.LANCZOS)
            canvas = Image.new('RGBA', (self.W, self.H), (0, 0, 0, 0))
            anchor_y = round(self.H * 0.93)
            canvas.alpha_composite(
                scaled, (round(self.W / 2 - w / 2),
                         round(anchor_y - h * 0.93)))
            small = canvas
        small = small.filter(ImageFilter.UnsharpMask(radius=.7, percent=55,
                                                     threshold=2))
        mask = small.getchannel('A').point(lambda a: 255 if a >= 150 else 0)
        rgb = Image.new('RGB', small.size, KEY)
        rgb.paste(small.convert('RGB'), mask=mask)
        return rgb

    # -- pose selection (pure; shared by Dock tick and preview frame) -------
    @staticmethod
    def pose_for(state, index, hover, gaze, blink, breath=0.0,
                 typing_key=None):
        """Return (base_key, pose, dx, dy, tilt, show_pupils).
        blink: False | 'x' crossfade | True closed. breath: fullness
        0..1 from BreathClock — body rises <=~1.2px, smooth human.
        No quantized bob anywhere (RC28)."""
        p = index * 2 * pi / N
        gx, gy = gaze
        rise = BREATH_AMPLITUDE.get(state, 1.0) * breath
        if state == 'Working':
            if blink is True:
                key = ('working', 3)
            elif typing_key is not None:
                key = typing_key
            else:
                key = typing_base_key(index)
            # Baked pupils only in Working: no overlay, no double eyes.
            # Breathing continues under typing; no stepped typing bob.
            return (key, 'working', gx * 0.8, gy * 0.4 - rise, 0, False)
        if state == 'Success':
            return (('idle', 0, True), 'idle', 0.0,
                    -rise - 1.2 * abs(sin(p)), 0, False)
        tilt = 0   # gaze variants carry the look; body parallax moves whole
        shake = 0.0
        if state == 'Failed':
            shake = 1.6 * sin(3 * p) * max(0.0, 1 - index / N)
        lift = -1.0 if hover else 0.0
        if blink is True:
            key = ('idle', 0, True)
        elif blink == 'x':
            key = ('idle_xblink',)
        elif hover and state == 'Rest':
            key = ('idle_hover',)
        else:
            bx, by = gaze_bucket(gaze)
            key = ('idle_gaze', bx, by)
        # RC29 user direction: NO turning animation in Rest (or any
        # front pose). Head/body never turn or parallax with gaze;
        # pupils move only. Body motion = breathing rise (dy) only.
        return (key, 'idle', shake, -rise + lift, tilt, False)

    def frame(self, state, index, hover=False, gx=0.0, gy=0.0, blink=False,
              ring=None, breath=0.0):
        """Still composition for previews/tests. NOT on the live tick path."""
        sc = self.scale
        working = state == 'Working'
        gaze = working_gaze(index) if working else clamp_gaze(gx, gy)
        key, pose, dx, dy, tilt, pupils = self.pose_for(
            state, index, hover, gaze, blink, breath=breath)
        accent = STATE_STYLE.get(state, STATE_STYLE['Rest'])[1]
        out = Image.new('RGB', (self.W, self.H), KEY)

        def paste_keyed(img, ox, oy):
            mask = Image.new('L', img.size, 0)
            px, km = img.load(), mask.load()
            for yy in range(img.height):
                for xx in range(img.width):
                    km[xx, yy] = 0 if px[xx, yy] == (1, 2, 3) else 255
            out.paste(img, (round(ox * sc), round(oy * sc)), mask)

        paste_keyed(self.shadow_breath if breath > 0.55 else self.shadow,
                    -gaze[0] * 1.0, max(0.0, dy) * 0.3)
        show_ring = RING_ENABLED if ring is None else bool(ring)
        if not show_ring:
            paste_keyed(self.halo, dx * 0.5, dy * 0.5)
        d = ImageDraw.Draw(out, 'RGBA')
        if show_ring:
            # Ring traces ALL OVER the character: CONTINUOUS gradient
            # ellipse enclosing the whole body, behind him, soft glow
            # underlay, STATIC shades (no running/travelling highlight).
            ring_box = tuple(round(v * sc) for v in RING_BOX)
            glow_c = _rgb(blend_colour(ring_colour(state),
                                       PALETTE['navy'], 0.55))
            d.arc(ring_box, 0, 360, fill=glow_c + (255,),
                  width=max(4, round(6 * sc)))
            for start, extent, colour in ring_segments(state, None):
                d.arc(ring_box, start, start + extent,
                      fill=_rgb(colour) + (255,),
                      width=max(2, round(2.6 * sc)))
        level = breath_level(breath)
        img = self.breath_bases.get((key, level), self.bases[key]) \
            if level else self.bases[key]
        paste_keyed(img, dx, dy)
        d = ImageDraw.Draw(out, 'RGBA')
        if state == 'Listening':
            for cx0 in (36, 96):
                cx, cy = (cx0 + dx) * sc, (38 + dy) * sc
                r = 2.6 * sc
                d.ellipse((cx - r, cy - r, cx + r, cy + r),
                          fill=_rgb(accent) + (255,))
        badge = {'Question': '?', 'Failed': '!', 'Success': '✓'}.get(state)
        if badge:
            bx, by, br = BADGE_CENTRE[0] * sc, BADGE_CENTRE[1] * sc, BADGE_RADIUS * sc
            d.ellipse((bx - br, by - br, bx + br, by + br),
                      fill=_rgb(accent) + (255,),
                      outline=_rgb(PALETTE['cream']) + (255,),
                      width=max(2, round(2 * sc)))
            if badge == '✓':
                d.line((bx - 4 * sc, by, bx - 1.2 * sc, by + 3.2 * sc,
                        bx + 5 * sc, by - 4 * sc),
                       fill=_rgb(PALETTE['ink']) + (255,),
                       width=max(2, round(2.6 * sc)), joint='curve')
            else:
                d.text((bx, by), badge, font=_font(round(13 * sc)),
                       anchor='mm', fill=_rgb(PALETTE['ink']) + (255,))
        return out


@lru_cache(maxsize=24)
def panel_plate(w, h, state='Rest'):
    """Rounded gradient card plate (3x supersampled), KEY outside corners."""
    ss = 3
    img = Image.new('RGB', (w * ss, h * ss), KEY)
    grad = _gradient((w * ss, h * ss), PALETTE['plate_top'], PALETTE['plate'])
    mask = Image.new('L', (w * ss, h * ss))
    ImageDraw.Draw(mask).rounded_rectangle((3, 3, w * ss - 4, h * ss - 4), 54, fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    accent = STATE_STYLE.get(state, STATE_STYLE['Rest'])[1]
    d.rounded_rectangle((3, 3, w * ss - 4, h * ss - 4), 54,
                        outline=_rgb(accent), width=4)
    d.line((54, 7, w * ss - 54, 7), fill=_rgb(PALETTE['cream']), width=3)
    return img.resize((w, h), Image.Resampling.LANCZOS)


def place(x, y, w, h, bounds):
    l, t, r, b = bounds
    return max(l, min(x, r - w)), max(t, min(y, b - h))


def snap(x, y, w, h, bounds, threshold=18):
    """Soft magnetic snap to the monitor work-area edges."""
    l, t, r, b = bounds
    if abs(x - l) <= threshold:
        x = l
    elif abs(x - (r - w)) <= threshold:
        x = r - w
    if abs(y - t) <= threshold:
        y = t
    elif abs(y - (b - h)) <= threshold:
        y = b - h
    return place(x, y, w, h, bounds)


# Takeover frame: static GLOWING neon frame (user direction: no
# running line around the whole screen; glowing neon frame instead).
# Continuous blue gradient shades, layered glow, brighter corners,
# NO travelling highlight. Pre-rendered per state/size.
FRAME_CORE = 3            # px, the visible continuous line itself
FRAME_GLOW = 13           # px, shaded glow zone (strip thickness 17)
FRAME_STRIP = 17
FRAME_DASH = None         # continuous: never dashed
FRAME_HIGHLIGHT = 0       # no running/travelling line (RC27)
FRAME_SOFTEN = 0.06       # near-pure neon shade

FRAME_GRADIENTS = {
    'Listening': ('#0026ff', '#0057ff', '#00a3ff', '#7dd7ff'),
    'Working':   ('#0038ff', '#0066ff', '#00c2ff', '#8be9ff'),
    'Question':  ('#1e40af', '#2563eb', '#60a5fa', '#bfdbfe'),
    'Success':   ('#0057ff', '#00a3ff', '#7dd7ff', '#cfeeff'),
    'Failed':    ('#1e3a8a', '#1d4ed8', '#5b8cff', '#93c5fd'),
}


def frame_colour(state):
    """State colour for the frame, or None when no frame (Rest)."""
    raw = STATE_STYLE.get(state, STATE_STYLE['Rest'])[2]
    return None if raw is None else blend_colour(raw, PALETTE['navy'],
                                                 FRAME_SOFTEN)


def frame_glow_colour(state):
    raw = STATE_STYLE.get(state, STATE_STYLE['Rest'])[2]
    return None if raw is None else blend_colour(raw, PALETTE['navy'], 0.52)


def frame_gradient(state):
    return FRAME_GRADIENTS.get(state)


def frame_strips(bounds, thickness=FRAME_STRIP):
    """Takeover frame as 4 edge strips inside the work area (taskbar safe).
    Strip is the glow zone; the drawn core line is FRAME_CORE px."""
    l, t, r, b = bounds
    w, h = r - l, b - t
    return [(w, thickness, l, t), (w, thickness, l, b - thickness),
            (thickness, h, l, t), (thickness, h, r - thickness, t)]


def frame_strip_spans(bounds):
    """Each strip's (start_frac, length_frac, reverse) along the screen
    perimeter, so gradient shades flow continuously around the corners:
    top L->R, right T->B, bottom R->L, left B->T."""
    l, t, r, b = bounds
    w, h = r - l, b - t
    per = 2.0 * (w + h)
    return [(0.0, w / per, False), (w / per, h / per, False),
            ((w + h) / per, w / per, True), ((2 * w + h) / per, h / per, True)]


def frame_strip_image(w, h, state, span):
    """Pre-rendered continuous gradient strip (KEY outside the line).
    Shaded layers: wide soft glow, mid shade, bright core, pale centre.
    Rendered once per state/size; the tick never redraws it."""
    stops = FRAME_GRADIENTS[state]
    start_frac, length_frac, reverse = span
    horizontal = w >= h
    length = w if horizontal else h
    img = Image.new('RGB', (w, h), KEY)
    px = img.load()
    mid = FRAME_STRIP // 2
    layers = ((FRAME_GLOW // 2, 0.78), (4, 0.55), (2, 0.30), (1, 0.0))
    for i0 in range(0, length, 4):
        i = i0
        j = (length - 1 - i) if reverse else i
        frac = start_frac + length_frac * j / max(1, length - 1)
        shade = gradient_colour(stops, frac)
        centre = _rgb(blend_colour(shade, '#ffffff', 0.45))
        for i in range(i0, min(length, i0 + 4)):
            for half, soften in layers:
                colour = _rgb(blend_colour(shade, PALETTE['navy'], soften)) if soften else _rgb(shade)
                for off in range(-half, half + 1):
                    if horizontal and 0 <= mid + off < h:
                        px[i, mid + off] = colour
                    elif not horizontal and 0 <= mid + off < w:
                        px[mid + off, i] = colour
            if horizontal:
                px[i, mid] = centre
            else:
                px[mid, i] = centre
    return img


def frame_highlight_span(length, phase_px):
    """RC27: no running line — always empty. Kept for API compatibility."""
    return (0, 0)


def monitor_at(x, y, root):
    try:
        import ctypes as c
        from ctypes import wintypes as w
        class Info(c.Structure):
            _fields_ = [('size', w.DWORD), ('screen', w.RECT), ('work', w.RECT), ('flags', w.DWORD)]
        u = c.windll.user32
        u.MonitorFromPoint.restype = w.HANDLE
        h = u.MonitorFromPoint(w.POINT(x, y), 2)
        info = Info()
        info.size = c.sizeof(info)
        if h and u.GetMonitorInfoW(w.HANDLE(h), c.byref(info)):
            a = info.work
            return a.left, a.top, a.right, a.bottom
    except (AttributeError, OSError):
        pass
    return (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())


def geometry(win, w, h, x, y):
    win.geometry(f'{w}x{h}+{x}+{y}')


class Dock:
    W, H = 132, 138          # logical px, Muse size; scales by DPI
    CARD_W = 320

    def __init__(self, root, runner, recorder, export, settings, quit_app, prefs=None):
        import tkinter as tk
        from PIL import ImageTk
        import time
        self.tk = tk
        self.clock = time.monotonic
        self.root, self.runner, self.recorder = root, runner, recorder
        self.prefs = prefs
        reduced = False
        try:
            reduced = bool(prefs.get('rc26_reduced_motion',
                                     prefs.get('rc25_reduced_motion'))) if prefs else False
        except Exception:
            pass
        self.motion = Motion(reduced=reduced)
        self.scale = dpi_scale(root)
        self.W = round(Dock.W * self.scale)
        self.H = round(Dock.H * self.scale)
        self.CARD_W = round(320 * self.scale)
        self.sprite = Sprite(scale=self.scale)
        self.photo = lambda im: ImageTk.PhotoImage(im, master=root)
        self.last = None
        self.drag = None
        self.moved = False
        self.ticket = self.expire = None
        self.hover = False
        self.gaze = (0.0, 0.0)
        self.breath_clock = BreathClock()
        self._gaze_spring = (Spring(0.0, 7.0), Spring(0.0, 7.0))
        self._body_spring = (Spring(0.0, 5.0), Spring(0.0, 5.0))
        self._last_draw_at = None
        self._pose_transition = None   # (start, from_working) settle-swap
        self.user_opened_panel = False
        self.panel_forced = False
        self._pill_text = None
        self.animation_paused = False   # settings open: no redraws
        self.events_pending = None      # hook: event pump has priority
        self._base_key = None
        self._shown_state = None
        self._transition_until = 0.0
        self._last_state = None
        self.frame_windows = []
        self.frame_canvases = []
        self.frame_highlights = []
        self.frame_photos = {}      # pre-rendered gradient strips, cached
        self._frame_phase = None
        self._frame_bounds = None
        self.frame_state = None
        self.context = ContextTracker()   # small task context pill
        self._context_key = None
        self.context_win = None
        self.context_canvas = None
        self.card_shown = False
        self.plate_key = None
        import ctypes
        try:
            self.double_delay = ctypes.windll.user32.GetDoubleClickTime()
        except AttributeError:
            self.double_delay = 400
        self.box = False
        self.answer = ''
        self.choice_items = []      # RC44 numbered choices
        self.step_label = ''        # RC44 agent_step / v253 label
        self.final_heard = ''
        self.quit_app = quit_app
        self.closed = False
        self.esc_at = -10.
        self.bounds = monitor_at(0, 0, root)
        l, t, r, b = self.bounds
        self.x, self.y = (l + r - self.W) // 2, t + 5
        saved = None
        try:
            saved = (prefs.get('rc26_dock_pos') or prefs.get('rc25_dock_pos')) if prefs else None
        except Exception:
            pass
        if (isinstance(saved, (list, tuple)) and len(saved) == 2 and
                all(isinstance(v, int) for v in saved)):
            self.bounds = monitor_at(saved[0], saved[1], root)
            self.x, self.y = place(saved[0], saved[1], self.W, self.H, self.bounds)
        root.overrideredirect(True)
        root.configure(bg=KEY)
        root.attributes('-topmost', True)
        if root.tk.call('tk', 'windowingsystem') == 'win32':
            root.attributes('-toolwindow', True)
            root.attributes('-transparentcolor', KEY)
        geometry(root, self.W, self.H, self.x, self.y)
        self.canvas = c = tk.Canvas(root, bg=KEY, highlightthickness=0, bd=0, cursor='hand2')
        c.pack(fill='both', expand=True)
        # Pre-rendered PhotoImages only: tick swaps images / moves ovals.
        self.photos = {key: self.photo(img)
                       for key, img in self.sprite.bases.items()}
        self.breath_photos = {key: self.photo(img) for key, img in
                              self.sprite.breath_bases.items()}
        self.shadow_photo = self.photo(self.sprite.shadow)
        self.shadow_breath_photo = self.photo(self.sprite.shadow_breath)
        self.halo_photo = self.photo(self.sprite.halo)
        sc = self.scale
        self.shadow_image = c.create_image(self.W // 2, 0, anchor='n',
                                           image=self.shadow_photo)
        self.halo_image = c.create_image(
            self.W // 2, 0, anchor='n', image=self.halo_photo,
            state='hidden' if RING_ENABLED else 'normal')
        # Ring traces all over the character: CONTINUOUS gradient-shaded
        # ellipse enclosing the whole body, behind him. Solid segments
        # with overlap = one unbroken shaded loop, never dashed.
        self.ring_glow = c.create_arc(
            RING_BOX[0] * sc, RING_BOX[1] * sc, RING_BOX[2] * sc,
            RING_BOX[3] * sc, start=0, extent=359.9, style='arc',
            outline=blend_colour(ring_colour('Rest'), PALETTE['navy'], 0.55),
            width=max(4, round(6 * sc)),
            state='normal' if RING_ENABLED else 'hidden')
        self.ring_items = [c.create_arc(
            RING_BOX[0] * sc, RING_BOX[1] * sc, RING_BOX[2] * sc,
            RING_BOX[3] * sc, start=-(start + extent), extent=extent,
            style='arc', outline=colour,
            width=max(2, round(2.6 * sc)),
            state='normal' if RING_ENABLED else 'hidden')
            for start, extent, colour in ring_segments('Rest')]
        self.arc_item = self.ring_items[0]
        self.image = c.create_image(self.W // 2, 0, anchor='n')
        self.pupil_items = []      # pupils baked into gaze variants (RC26)
        self.highlight_items = []
        self.dot_items = [c.create_oval(0, 0, 1, 1, fill=PALETTE['blue'],
                                        outline='', state='hidden')
                          for _ in range(2)]
        self.badge_item = c.create_oval(
            (BADGE_CENTRE[0] - BADGE_RADIUS) * sc,
            (BADGE_CENTRE[1] - BADGE_RADIUS) * sc,
            (BADGE_CENTRE[0] + BADGE_RADIUS) * sc,
            (BADGE_CENTRE[1] + BADGE_RADIUS) * sc,
                                        fill=PALETTE['amber'],
                                        outline=PALETTE['cream'],
                                        width=max(2, round(2 * sc)),
                                        state='hidden')
        self.badge_text = c.create_text(BADGE_CENTRE[0] * sc, BADGE_CENTRE[1] * sc, text='?',
                                        fill=PALETTE['ink'],
                                        font=('Segoe UI', 10, 'bold'),
                                        state='hidden')
        self.badge_check = c.create_line(98 * sc, 14 * sc, 100.8 * sc, 17.2 * sc,
                                         107 * sc, 10 * sc,
                                         fill=PALETTE['ink'],
                                         width=max(2, round(3 * sc)),
                                         state='hidden')
        self.status = c.create_text(self.W // 2, 124 * sc, fill=PALETTE['teal'],
                                    font=('Segoe UI', 10, 'bold'))
        self.menu = tk.Menu(root, tearoff=False)
        for name, action in zip(MENU, (self.stop, export, settings, self.quit)):
            self.menu.add_command(label=name, command=action)
        c.bind('<ButtonPress-1>', self.press)
        c.bind('<B1-Motion>', self.move)
        c.bind('<ButtonRelease-1>', self.release)
        c.bind('<Button-3>', self.popup)
        c.bind('<Enter>', lambda e: self._hover(True))
        c.bind('<Leave>', lambda e: self._hover(False))

        # Minimal floating card: header + status pill, reply, entry, Stop.
        self.card = tk.Toplevel(root, bg=KEY)
        self.card.withdraw()
        self.card.title('SkyDost reply')
        self.card.overrideredirect(True)
        self.card.attributes('-topmost', True)
        if root.tk.call('tk', 'windowingsystem') == 'win32':
            try:
                self.card.attributes('-toolwindow', True)
                self.card.attributes('-transparentcolor', KEY)
            except Exception:
                pass
        self.card_canvas = tk.Canvas(self.card, bg=KEY, highlightthickness=0, bd=0)
        self.card_canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.card_image = self.card_canvas.create_image(0, 0, anchor='nw')
        self.header = tk.Frame(self.card, bg=PALETTE['plate_top'])
        self.title_label = tk.Label(self.header, text=f'SkyDost • {VERSION_LABEL}',
                                    bg=PALETTE['plate_top'], fg=PALETTE['cream'],
                                    font=('Segoe UI', 12, 'bold'))
        self.title_label.pack(side='left')
        self.pill = tk.Label(self.header, text=STATE_STYLE['Rest'][0],
                             bg=PALETTE['plate_top'], fg=PALETTE['teal'],
                             font=('Segoe UI', 10, 'bold'))
        self.pill.pack(side='right')
        self.activity = tk.Canvas(self.card, bg=PALETTE['plate'], height=4,
                                  highlightthickness=0, bd=0)
        self.reply = tk.Text(self.card, wrap='word', height=1, bd=0, highlightthickness=0,
                             bg=PALETTE['plate'], fg=PALETTE['cream'],
                             font=('Segoe UI', 11), padx=4, pady=5,
                             width=36, cursor='arrow', state='disabled')
        self.step_pill = tk.Label(self.card, text='', bg=PALETTE['plate'],
                                  fg=PALETTE['teal'],
                                  font=('Segoe UI', 10, 'bold'), anchor='w')
        from .voice_meter import VoiceBars
        self.voice_bars = VoiceBars()
        self.meter = tk.Canvas(self.card, width=68, height=22,
                               bg=PALETTE['plate'], highlightthickness=0, bd=0)
        self.choice_bar = tk.Frame(self.card, bg=PALETTE['plate'])
        self.entry = tk.Entry(self.card, relief='flat', bg='#263154', fg=PALETTE['cream'],
                              insertbackground=PALETTE['cream'],
                              font=('Segoe UI', 11), width=36)
        self.stop_button = tk.Button(self.card, text='■ Stop', command=self.stop,
                                     bg=PALETTE['burgundy'], fg=PALETTE['cream'],
                                     activebackground='#a62d44',
                                     activeforeground=PALETTE['cream'],
                                     relief='flat', bd=0, font=('Segoe UI', 11, 'bold'),
                                     cursor='hand2')
        self.editable_voice = None
        # Small context pill attached under the character: shows what the
        # task is doing while the screen lines are visible (Opening
        # YouTube… -> YouTube opened ✓). Click-through, English only.
        self.context_win = tk.Toplevel(root, bg=KEY)
        self.context_win.withdraw()
        self.context_win.overrideredirect(True)
        self.context_win.attributes('-topmost', True)
        if root.tk.call('tk', 'windowingsystem') == 'win32':
            try:
                self.context_win.attributes('-toolwindow', True)
                self.context_win.attributes('-transparentcolor', KEY)
            except Exception:
                pass
        self.context_canvas = tk.Canvas(self.context_win, bg=KEY,
                                        highlightthickness=0, bd=0)
        self.context_canvas.pack(fill='both', expand=True)
        self.entry.bind('<Return>', self.send)
        self.entry.bind('<KP_Enter>', self.send)
        self.reply.bind('<Button-1>', self.reply_click)
        self.reply.bind('<MouseWheel>', lambda e: self.reply.yview_scroll(-1 if e.delta > 0 else 1, 'units'))
        self.draw()
        root.deiconify()
        self.tick()

    # -- character ---------------------------------------------------------
    def _hover(self, on):
        self.hover = bool(on)
        self.last = None
        self.draw()

    def _update_gaze(self, state, dt=0.05):
        """Eyes track the mouse pointer (Rest/Listening/Question/Failed)
        through a critically damped spring: precise, no jumps/overshoot.
        Working: gaze locked on the laptop. Reduced motion: centred."""
        if self.motion.reduced:
            self.gaze = (0.0, 0.0)
        elif state == 'Working':
            self.gaze = WORKING_GAZE
            self._gaze_spring[0].x, self._gaze_spring[1].x = WORKING_GAZE
            self._gaze_spring[0].v = self._gaze_spring[1].v = 0.0
        else:
            target = (0.0, -0.2) if state == 'Success' else self.gaze
            if state != 'Success':
                try:
                    x, y = self.root.winfo_pointerx(), self.root.winfo_pointery()
                    if isinstance(x, int) and isinstance(y, int):
                        target = gaze_from_pointer(
                            x, y, self.x + self.W // 2,
                            self.y + round(42 * self.scale))
                except Exception:
                    pass
            self.gaze = clamp_gaze(
                self._gaze_spring[0].update(target[0], dt),
                self._gaze_spring[1].update(target[1], dt))
        return self.gaze

    def draw(self):
        """Cheap tick: cached image swap + canvas coords only. No Pillow.
        Dirty-checked: unchanged frame/gaze does zero canvas work."""
        now = self.clock()
        dt = 0.05 if self._last_draw_at is None else \
            max(0.0, min(0.25, now - self._last_draw_at))
        self._last_draw_at = now
        self.motion.expire(now)
        s = self.motion.state
        gaze = self._update_gaze(s, dt)
        blink = False if self.motion.reduced else blink_phase(now, s)
        index = self.motion.index(now)
        breath = self.breath_clock.update(now, s, self.motion.reduced)
        typing_key = typing_key_at(now - self.motion.since) \
            if s == 'Working' and not self.motion.reduced else None
        base_key, pose, dx, dy, tilt, pupils = Sprite.pose_for(
            s, index, self.hover, gaze, blink, breath=breath,
            typing_key=typing_key)
        # Body parallax through a spring: head/body lag the gaze a
        # little, precise smooth control, never a step.
        # RC29: no body parallax/turn spring in Rest/front poses.
        # dx is 0 there; dy is breathing only, already smooth.
        # Pose change WITHOUT turning (user direction): settle-swap.
        # One pose visible in every frame; never a ghost double.
        # Work itself already started; animation only catches up.
        if self._shown_state is not None and s != self._shown_state and \
                (state_uses_laptop(s) != state_uses_laptop(self._shown_state)):
            if self.motion.reduced:
                self._pose_transition = None
            else:
                self._pose_transition = (now, state_uses_laptop(self._shown_state))
        self._shown_state = s
        level = breath_level(breath)
        if self._pose_transition is not None:
            started, from_working = self._pose_transition
            frame = pose_transition_frame((now - started) * 1000)
            if frame is None:
                self._pose_transition = None
            else:
                side, settle, settle_dy = frame
                working_side = from_working if side == 'old' \
                    else state_uses_laptop(s)
                base_key = ('working_settle' if working_side
                            else 'idle_settle', settle)
                dy += settle_dy
                level = 0
        if self.context.expire(now):
            self._sync_context()
        gaze_q = (round(gaze[0] * 20) / 20, round(gaze[1] * 20) / 20)
        pill_text = 'Double-click to talk' if (s == 'Rest' and self.hover) \
            else PILL_LABEL[s]
        key = (s, base_key, level, round(dx * 4) / 4, round(dy * 4) / 4,
               gaze_q, self.hover, blink, pill_text,
               typing_key if s == 'Working' else None,
               index // 3 if s in ('Listening', 'Working', 'Question')
               and not self.motion.reduced else 0)
        if self.last == key:
            return
        c = self.canvas
        photo_key = (base_key, level)
        if photo_key != self._base_key:
            self._base_key = photo_key
            photo = self.breath_photos.get(photo_key) if level else None
            c.itemconfig(self.image,
                         image=photo or self.photos[base_key])
        sc = self.scale
        c.coords(self.image, self.W // 2 + dx * sc, dy * sc)
        c.itemconfig(self.shadow_image, image=(
            self.shadow_breath_photo if breath > 0.55
            else self.shadow_photo))
        c.coords(self.shadow_image, self.W // 2,
                  max(0.0, dy) * 0.3 * sc)
        # Ring (variant A) static continuous blue shades, or soft halo
        # (variant B, RING_ENABLED False). No running/travelling shade.
        accent = STATE_STYLE[s][1]
        c.coords(self.halo_image, self.W // 2,
                 dy * 0.5 * sc)
        c.itemconfig(self.halo_image,
                     state='hidden' if RING_ENABLED else 'normal')
        c.itemconfig(self.ring_glow, outline=blend_colour(
            ring_colour(s), PALETTE['navy'], 0.55),
            state='normal' if RING_ENABLED else 'hidden')
        for item, (_start, _extent, colour) in zip(
                self.ring_items, ring_segments(s, None)):
            c.itemconfig(item, outline=colour,
                         state='normal' if RING_ENABLED else 'hidden')
        # Listening headphone dots / outcome badge: show-hide only.
        for item, cx0 in zip(self.dot_items, (36, 96)):
            if s == 'Listening':
                cx = (cx0 + dx) * sc
                cy = (38 + dy) * sc
                r = 2.6 * sc
                c.coords(item, cx - r, cy - r, cx + r, cy + r)
                c.itemconfig(item, state='normal')
            else:
                c.itemconfig(item, state='hidden')
        badge = {'Question': '?', 'Failed': '!'}.get(s)
        c.itemconfig(self.badge_item, fill=accent,
                     state='normal' if s in ('Question', 'Failed', 'Success')
                     else 'hidden')
        c.itemconfig(self.badge_text, text=badge or '',
                     state='normal' if badge else 'hidden')
        c.itemconfig(self.badge_check,
                     state='normal' if s == 'Success' else 'hidden')
        if pill_text != self._pill_text or s != self._last_state:
            # One pill, one text, plate sized to the text (tooltip
            # inside the pill, never spilling/overlapping).
            self._pill_text = pill_text
            half = pill_width(pill_text) / 2
            c.delete('plate')
            c.create_line((66 - half + 12) * sc, 124 * sc,
                          (66 + half - 12) * sc, 124 * sc,
                          width=round(24 * sc), fill=PLATE,
                          capstyle='round', tags='plate')
            c.tag_lower('plate')
            c.coords(self.status, self.W // 2, 124 * sc)
            c.itemconfig(self.status, text=pill_text, fill=accent,
                         font=('Segoe UI', 9 if len(pill_text) > 16 else 10,
                               'bold'))
        if s != self._last_state:
            self._last_state = s
            self.pill.config(text=STATE_STYLE[s][0], fg=accent)
            if s in ('Rest', 'Success') and not self.user_opened_panel:
                self.panel_forced = False
                self.layout()      # panel closes; context pill speaks
            self._sync_frame(s)
            self._sync_context()
            if self.box or self.answer:
                self.layout()
        self._draw_frame_highlight()
        self._draw_activity(s, index)
        self.last = key

    def _draw_activity(self, state, index):
        if not self.card_shown or state not in ('Listening', 'Working'):
            return
        try:
            w = self.card.winfo_width()
            if not isinstance(w, int) or w < 80:
                w = self.CARD_W
            self.activity.delete('activity')
            seg = 84
            pos = (index / N) * (w + seg) - seg
            self.activity.create_line(max(0, pos), 2, min(w, pos + seg), 2, width=4,
                                      fill=STATE_STYLE[state][1], capstyle='round',
                                      tags='activity')
        except Exception:
            pass

    def tick(self):
        """Throttled animation tick. Event pump and real status changes
        always win; animation frames drop, work never waits."""
        if self.closed:
            return
        try:
            state_changed = self.motion.state != self._last_state
            pending = False
            if callable(self.events_pending):
                try:
                    pending = bool(self.events_pending())
                except Exception:
                    pending = False
            if pending and not state_changed:
                self._tick_scheduled = True
                self.root.after(12, self.tick)  # events drain first
                return
            if (self.animation_paused or (self.drag is not None and self.moved)) \
                    and not state_changed:
                self._tick_scheduled = True
                self.root.after(120, self.tick)  # drag/settings
                return
            self.draw()
        finally:
            if not self.closed:
                if self.motion.reduced:
                    delay = 200
                elif self.motion.state == 'Rest':
                    delay = 50        # 20fps breathing, dirty-checked
                else:
                    delay = 40        # 25fps listening/working/outcome
                # Avoid double-scheduling after the early-return paths:
                if getattr(self, '_tick_scheduled', False):
                    self._tick_scheduled = False
                else:
                    self.root.after(delay, self.tick)

    # -- takeover frame: continuous gradient neon line + context pill ----
    def _sync_frame(self, state):
        colour = frame_colour(state)
        if colour is None:
            self._hide_frame()
            self._sync_context()
            return
        if self.frame_state == state and self.frame_windows \
                and self._frame_bounds == self.bounds:
            self._sync_context()
            return
        self.frame_state = state
        self._frame_bounds = self.bounds
        tk = self.tk
        while len(self.frame_windows) < 4:
            win = tk.Toplevel(self.root, bg=KEY)
            win.withdraw()
            win.overrideredirect(True)
            win.attributes('-topmost', True)
            if self.root.tk.call('tk', 'windowingsystem') == 'win32':
                try:
                    win.attributes('-toolwindow', True)
                    win.attributes('-transparentcolor', KEY)
                except Exception:
                    pass
            canvas = tk.Canvas(win, bg=KEY, highlightthickness=0, bd=0)
            canvas.pack(fill='both', expand=True)
            self.frame_windows.append(win)
            self.frame_canvases.append(canvas)
            self.frame_highlights.append(None)
        strips = frame_strips(self.bounds)
        spans = frame_strip_spans(self.bounds)
        for idx, (canvas, (w, h, x, y), span) in enumerate(
                zip(self.frame_canvases, strips, spans)):
            canvas.delete('frame')
            # Pre-rendered continuous gradient strip (cached per
            # state/size): shaded glow + bright core, no dashes/gaps.
            cache_key = (state, w, h, idx)
            if cache_key not in self.frame_photos:
                self.frame_photos[cache_key] = self.photo(
                    frame_strip_image(w, h, state, span))
            canvas.create_image(0, 0, anchor='nw',
                                image=self.frame_photos[cache_key],
                                tags='frame')
            self.frame_highlights[idx] = None  # static glow, no running line
        for win, (w, h, x, y) in zip(self.frame_windows, strips):
            geometry(win, w, h, x, y)
            self._click_through(win)
            try:
                win.attributes('-alpha', 0.94)
            except Exception:
                pass
            win.deiconify()
        self._frame_phase = None
        self._draw_frame_highlight()
        self._sync_context()

    def _draw_frame_highlight(self):
        """RC27: glowing neon frame is static — no running line."""
        return

    def _sync_context(self):
        """Show/hide the small context pill with the screen lines."""
        text = self.context.text
        state = self.motion.state
        if not text or state == 'Rest' or self.context_win is None \
                or self.card_shown:
            if self._context_key is not None:
                self._context_key = None
                try:
                    self.context_win.withdraw()
                except Exception:
                    pass
            return
        sc = self.scale
        width = round(min(self.bounds[2] - self.bounds[0] - 16,
                          max(124 * sc, (46 + len(text) * 7.6) * sc)))
        height = round(30 * sc)
        key = (text, state, width, height)
        if key != self._context_key:
            self._context_key = key
            c = self.context_canvas
            c.delete('context')
            accent = ring_colour(state)   # blue shades accent
            c.create_line(height // 2, height // 2, width - height // 2,
                          height // 2, width=height - 2,
                          fill=blend_colour(accent, PALETTE['navy'], 0.45),
                          capstyle='round', tags='context')
            c.create_line(height // 2, height // 2, width - height // 2,
                          height // 2, width=height - 6, fill=PLATE,
                          capstyle='round', tags='context')
            r = max(3, round(3.5 * sc))
            cx, cy = round(17 * sc), height // 2
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=accent,
                          outline='', tags='context')
            c.create_text(round(27 * sc), height // 2, text=text,
                          anchor='w', fill=PALETTE['cream'],
                          font=('Segoe UI', 10, 'bold'), tags='context')
        self._place_context(width, height)
        self._click_through(self.context_win)
        try:
            self.context_win.deiconify()
            self.context_win.attributes('-topmost', True)
        except Exception:
            pass

    def _place_context(self, width=None, height=None):
        if self._context_key is None:
            return
        _text, _state, width, height = self._context_key
        x = self.x + (self.W - width) // 2
        y = self.y + self.H + 6
        if y + height > self.bounds[3] - 8:
            y = self.y - height - 6
        x, y = place(x, y, width, height,
                     (self.bounds[0] + 8, self.bounds[1] + 8,
                      self.bounds[2] - 8, self.bounds[3] - 8))
        geometry(self.context_win, width, height, x, y)

    @staticmethod
    def _click_through(win):
        if not sys.platform.startswith('win'):
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            hwnd = ctypes.c_void_p(u.GetParent(win.winfo_id()) or win.winfo_id())
            # WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x20 | 0x08000000 | 0x80)
            try:  # WDA_EXCLUDEFROMCAPTURE: keep frame out of screenshots/planner
                u.SetWindowDisplayAffinity(hwnd, 0x11)
            except Exception:
                pass
        except Exception:
            pass

    def _hide_frame(self):
        self.frame_state = None
        for win in self.frame_windows:
            try:
                win.withdraw()
            except Exception:
                pass

    # -- drag / click --------------------------------------------------------
    def cancel_click(self):
        if self.ticket is not None:
            self.root.after_cancel(self.ticket)
            self.ticket = None

    def press(self, e):
        self.drag = (e.x_root, e.y_root, self.x, self.y)
        self.moved = False

    def move(self, e):
        if self.drag is None:
            return
        a, b, x, y = self.drag
        dx, dy = e.x_root - a, e.y_root - b
        if not self.moved and max(abs(dx), abs(dy)) < 4:
            return
        self.moved = True
        self.cancel_click()
        self.bounds = monitor_at(e.x_root, e.y_root, self.root)
        self.x, self.y = place(x + dx, y + dy, self.W, self.H, self.bounds)
        geometry(self.root, self.W, self.H, self.x, self.y)
        self.anchor_card()
        self._place_context()

    def release(self, e):
        if self.drag is None:
            return
        self.drag = None
        if self.moved:
            self.x, self.y = snap(self.x, self.y, self.W, self.H, self.bounds)
            geometry(self.root, self.W, self.H, self.x, self.y)
            self.anchor_card()
            self._place_context()
            if self.prefs is not None:
                try:
                    self.prefs.set('rc26_dock_pos', [self.x, self.y])
                except Exception:
                    pass
            return
        if self.ticket is not None:
            self.cancel_click()
            self.mic()
        else:
            self.ticket = self.root.after(self.double_delay, self.toggle)

    def popup(self, e):
        self.cancel_click()
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def toggle(self):
        self.ticket = None
        self.box = not self.box
        self.user_opened_panel = self.box
        if not self.box:
            self.panel_forced = False
        self.layout()

    # -- card ----------------------------------------------------------------
    def anchor_card(self):
        if not (self.box or self.answer or self.choice_items):
            return
        h = self.card.winfo_reqheight()
        if not isinstance(h, int) or h < 40:
            h = 96
        transcript = self.answer.startswith(('Hearing…', 'Speak now', 'Heard:'))
        avail_w = self.bounds[2] - self.bounds[0] - 16
        avail_h = self.bounds[3] - self.bounds[1] - 16
        w = min(round((420 if transcript else 320) * self.scale), avail_w)
        h = min(h, avail_h)
        if transcript:
            x, y = self.bounds[0] + 8, self.bounds[1] + 8
        else:
            x = self.x + (self.W - w) // 2
            y = self.y + self.H + 6
            if y + h > self.bounds[3] - 8:
                y = self.y - h - 6
        x, y = place(x, y, w, h, (self.bounds[0] + 8, self.bounds[1] + 8,
                                  self.bounds[2] - 8, self.bounds[3] - 8))
        geometry(self.card, w, h, x, y)
        plate_key = (w, h, self.motion.state)
        if plate_key != self.plate_key:
            self.plate_key = plate_key
            self.plate_photo = self.photo(panel_plate(w, h, self.motion.state))
            self.card_canvas.itemconfig(self.card_image, image=self.plate_photo)

    def layout(self):
        for widget in (self.header, self.activity, self.step_pill, self.meter,
                       self.reply, self.choice_bar, self.entry, self.stop_button):
            widget.pack_forget()
        # Panel never auto-opens during Listening/Working (video flaw):
        # only explicit user click, Question/Failed, or edit review.
        # The context pill carries progress/completion instead.
        if not self.box and not self.user_opened_panel \
                and not self.panel_forced:
            self.card_shown = False
            self.card.withdraw()
            self._sync_context()
            return
        if not self.answer and not self.box and not self.choice_items:
            self.card_shown = False
            self.card.withdraw()
            return
        active = self.motion.state in ('Listening', 'Working')
        self.header.pack(fill='x', padx=16, pady=(10, 2))
        if active:
            self.activity.pack(fill='x', padx=16, pady=(2, 4))
        if self.step_label and active:
            self.step_pill.configure(text='⚡ ' + self.step_label)
            self.step_pill.pack(fill='x', padx=16, pady=(2, 2))
        if self.motion.state == 'Listening':
            self.meter.pack(anchor='w', padx=16, pady=(0, 2))
        if self.answer:
            self.reply.configure(state='normal')
            self.reply.delete('1.0', 'end')
            self.reply.insert('1.0', self.answer)
            lines = sum(1 + len(line) // 40 for line in self.answer.split('\n'))
            self.reply.configure(state='disabled', height=min(9, lines))
            self.reply.pack(fill='x', padx=16, pady=(2, 4))
        if self.choice_items:
            self.choice_bar.pack(fill='x', padx=16, pady=(2, 4))
        if self.box:
            self.entry.pack(fill='x', padx=16, pady=(2, 6), ipady=6)
        if active:
            self.stop_button.pack(fill='x', padx=16, pady=(2, 12), ipady=4)
        elif self.answer or self.box:
            self.header.pack_configure(pady=(10, 8))
        self.card.update_idletasks()
        self.anchor_card()
        self.card_shown = True
        self._sync_context()
        self.card.deiconify()
        if self.box:
            self.entry.focus_force()

    def clear_reply(self):
        if self.expire is not None:
            self.root.after_cancel(self.expire)
        self.expire = None
        self.answer = ''
        self.step_label = ''
        self.panel_forced = False
        self.layout()

    def notice(self, text, sticky=False, force=False):
        self.clear_reply()
        self.answer = text
        self.panel_forced = bool(force)
        self.layout()
        if not sticky:
            self.expire = self.root.after(9000, self.clear_reply)

    # -- commands (unchanged workflow) ---------------------------------------
    def submit(self, text, voice):
        if self.runner.status != 'Ready':
            return
        if hasattr(self, 'sleep_mic'):
            self.sleep_mic()
        self.final_heard = ""
        self.editable_voice = None
        if hasattr(self, 'hide_badges') and not voice:
            self.hide_badges()
        self.box = False
        self.set_choices([])
        self.clear_reply()
        self.step_label = 'Listening…' if voice else 'Running command…'
        if voice:
            self.context.listening()
        elif text:
            self.context.command(text)
        self.motion.start(voice, self.clock())   # cheap state change only
        try:
            # Work starts FIRST; notice/animation follow and never delay it.
            self.runner.submit(text, 'voice' if voice else 'typed')
        except Exception:
            self.motion.show('Failed', self.clock())
            self.last = None
            self.draw()
            self.notice('The command could not start. Please try again.',
                        force=True)
            return
        self.last = None
        self.draw()

    def reply_click(self, event=None):
        if self.editable_voice and self.motion.state != 'Rest':
            return self.correct_voice(event)
        if self.motion.state == 'Rest':
            self.clear_reply()
        return None

    def correct_voice(self, event=None):
        item = getattr(self, 'editable_voice', None)
        task = self.runner.current
        if not item or not task or task.id != item[0] or task.finished or task.data.get('captions'):
            return
        if task.data.get('committed'):
            return
        self.stop()
        self.editable_voice = None
        self.entry.delete(0, 'end')
        self.entry.insert(0, item[1])
        self.box = True
        self.user_opened_panel = True
        self.panel_forced = True
        self.answer = 'Edit the transcript, then press Enter.'
        self.layout()
        self.entry.icursor('end')
        self.entry.xview_moveto(1)
        return 'break'

    def send(self, event=None):
        text = self.entry.get().strip()
        if text and self.runner.status == 'Ready':
            self.entry.delete(0, 'end')
            self.submit(text, False)
        return 'break'

    def mic(self):
        _vt = getattr(self, 'v253_toggle', None)
        if _vt is not None and _vt():
            return
        if self.runner.status == 'Listening':
            self.recorder.finish.set()
        else:
            self.submit(None, True)

    # -- RC44 hooks grafted onto the RC29 avatar ---------------------------
    def set_choices(self, labels):
        self.choice_items = list(labels or [])
        try:
            for child in self.choice_bar.winfo_children():
                child.destroy()
            if self.choice_items:
                import tkinter as tk
                for idx, label in self.choice_items[:8]:
                    txt = f"{idx}" if len(self.choice_items) > 5 else f"{idx}. {label[:26]}"
                    b = tk.Button(self.choice_bar, text=txt, bg='#5b21b6', fg='white',
                                  activebackground='#7c3aed', activeforeground='white',
                                  relief='flat', bd=0, padx=9, pady=4,
                                  font=('Segoe UI', 10, 'bold'), cursor='hand2',
                                  command=lambda n=idx: self.pick_choice(n))
                    b.pack(side='left', padx=3, pady=2)
                self.panel_forced = True
            self.layout()
        except Exception:
            pass

    def pick_choice(self, num):
        if self.runner.status == 'Ready':
            self.set_choices([])
            self.submit(str(num), False)

    def update_levels(self, bands):
        if not bands or self.motion.state != 'Listening':
            return
        try:
            now_ms = self.clock() * 1000.0
            self.voice_bars.level(bands, now_ms)
            self._draw_meter(now_ms)
        except Exception:
            pass

    def _draw_meter(self, now_ms):
        try:
            self.voice_bars.advance(now_ms)
            m = self.meter
            m.delete('bars')
            for i, h in enumerate(self.voice_bars.heights):
                px = 6 + i * 12
                bh = max(4, round(4 + h * 15))
                y0 = (22 - bh) / 2
                m.create_line(px, y0, px, y0 + bh, width=6,
                              fill=PALETTE['teal'], capstyle='round', tags='bars')
        except Exception:
            pass

    def event(self, kind, data):
        self.context.update(kind, data, self.clock())
        if kind == 'v253_state':
            st = data.get('state', 'Rest')
            if st in ('Listening', 'Working'):
                self.motion.stopped = False
                self.motion.set(st, self.clock())
                self.step_label = 'Gemini Live (v2.5.3)…' if st == 'Listening' else 'Executing CMD…'
                if st == 'Listening' and not self.answer:
                    self.answer = 'Listening… (double-click or Ctrl+Shift+Space to pause)'
                    self.panel_forced = True
            else:
                self.motion.set('Rest', self.clock())
                self.voice_bars.reset()
                self.step_label = ''
            self.last = None
            self.draw()
            self.layout()
            return
        if kind == 'v253_transcript' and not self.motion.stopped:
            txt = str(data.get('text') or '').strip()
            if txt:
                self.answer = txt
                self.panel_forced = True
                self.layout()
                try:
                    self.reply.see('end')
                except Exception:
                    pass
            return
        if kind == 'audio_levels' and not self.motion.stopped and self.motion.state == 'Listening':
            self.update_levels(data.get('bands'))
            return
        if kind == 'agent_step' and not self.motion.stopped:
            self.step_label = data.get('text', '')
            if self.motion.state == 'Working':
                self.layout()
            return
        if kind == 'partial' and not self.motion.stopped and self.motion.state == 'Listening':
            if self.expire is not None:
                self.root.after_cancel(self.expire)
            self.expire = None
            self.editable_voice = (data.get('id'), data['text'])
            self.answer = "Hearing… " + data["text"] + "\nClick to edit"
            self.layout()
            self.reply.see("end")
        elif kind == 'transcript' and not self.motion.stopped:
            self.final_heard = data['text']
            self.editable_voice = (data.get('id'), self.final_heard)
            # RC29 merge: base RC25 display semantics preserved
            # (command shown before/with result); panel itself does
            # not auto-open — context pill carries progress.
            self.step_label = 'Executing…'
            self.answer = "You: " + self.final_heard + "\nWorking…"
            self.layout()
            self.reply.see("end")
            self.root.update_idletasks()
        elif kind == 'fallback' and not self.motion.stopped:
            self.notice(data["text"])
        elif kind == 'edit_review' and not self.motion.stopped:
            self.entry.delete(0, 'end')
            self.entry.insert(0, data['text'])
            self.box = True
            self.user_opened_panel = True
            self.panel_forced = True
            self.layout()
        elif kind == 'commit':
            self.editable_voice = None
            if not self.motion.stopped:
                self.clear_reply()
        elif kind == 'hotkey':
            self.mic()
        elif kind == 'status':
            if data['status'] == 'Working' and self.answer.startswith('Speak now'):
                self.clear_reply()
            self.motion.set(data['status'], self.clock())
            self.last = None
            self.draw()
            self._sync_context()
        elif kind == 'result':
            self.root.attributes('-topmost', True)
            outcome = data.get('outcome')
            message = data.get('message', '')
            if self.motion.stopped or message.startswith(('Stopped', 'Cancelled')):
                # A user stop is not an error: settle quietly to Rest.
                self.motion.state, self.motion.since, self.motion.until = \
                    'Rest', self.clock(), None
            elif outcome == 'question':
                self.motion.show('Question', self.clock())
            elif outcome == 'failed':
                self.motion.show('Failed', self.clock())
            else:
                self.motion.show('Success', self.clock())
            self.last = None
            self.draw()
            self._sync_context()
            if outcome != 'question':
                self.set_choices([])
            if not self.motion.stopped:
                heard = getattr(self, 'final_heard', '')
                self.final_heard = ''
                msg = message
                if heard:
                    msg = 'You: ' + heard + '\n\n' + msg
                self.notice(msg, outcome == 'question' or msg.startswith('Conversation captions'),
                            force=outcome in ('question', 'failed'))
        elif kind == 'sys':
            self.notice(data['text'], force=True)

    def stop(self):
        self.cancel_click()
        _vs = getattr(self, 'v253_stop', None)
        if _vs is not None:
            try: _vs()
            except Exception: pass
        self.set_choices([])
        self.step_label = ''
        if hasattr(self, 'hide_badges'):
            self.hide_badges()
        if hasattr(self, 'sleep_mic'):
            self.sleep_mic()
        if hasattr(self, 'cancel_choices'):
            self.cancel_choices()
        self.motion.stop(self.clock())
        self.context.stop()
        self.box = False
        self.user_opened_panel = False
        self.panel_forced = False
        self.clear_reply()
        self.last = None
        self.draw()
        self.runner.stop()
        self.recorder.finish.set()

    def escape(self):
        now = self.clock()
        if now - self.esc_at < 1:
            self.stop()
            self.esc_at = -10.
        else:
            self.esc_at = now

    def quit(self):
        if self.closed:
            return
        self.closed = True
        try:
            self._hide_frame()
            self.context.stop()
            self._sync_context()
            self.stop()
        finally:
            self.quit_app()
