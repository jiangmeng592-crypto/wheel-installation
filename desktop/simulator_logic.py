"""Offline wheel state machine: no Qt, serial port, GPIO or NFC access."""
from dataclasses import dataclass
from protocol import REALMS

REALM_ORDER = 'ABCDEF'
REALM_NAMES = dict(zip(REALM_ORDER, ('天道', '人道', '饿鬼', '地狱', '畜生', '阿修罗')))


def shortest_turn(angle, realm):
    """Physical clockwise screen degrees; A starts at the fixed top pointer."""
    target = -REALM_ORDER.index(realm) * 60.0
    delta = (target - angle + 180.0) % 360.0 - 180.0
    # Deterministic positive half-turn, like firmware choosing a positive phase move.
    return delta


def outer_at_pointer(x, y, rotation):
    """Sector at a clicked point. x/y are relative to wheel centre."""
    import math
    clockwise = math.degrees(math.atan2(x, -y))
    return int(((clockwise - rotation + 15.0) % 360.0) // 30.0) + 1


@dataclass
class Motion:
    start: float
    delta: float
    duration: float
    elapsed: float = 0.0


class Simulation:
    STABLE_SECONDS = 0.6
    OUTPUT_DEGREES_PER_SECOND = 250 * 360 / 13600

    def __init__(self):
        self.speed = 6.0
        self.reset()

    def reset(self):
        self.angle = 0.0
        self.outer = None
        self.outer_rotation = 0.0
        self.accepted = None
        self.executed = None
        self.pending = None
        self.target = None
        self.current_realm = 'A'
        self.stable_elapsed = 0.0
        self.motion = None
        self.stopped = False
        self.events = [{'event': 'RESET', 'realm': 'A'}]

    @property
    def settling(self):
        return self.outer is not None and self.outer != self.accepted

    def select(self, n):
        if type(n) is not int or not 1 <= n <= 12:
            raise ValueError('第三层编号必须是1～12')
        if self.stopped:
            return False
        if n != self.outer:
            self.outer = n
            self.outer_rotation = -(n - 1) * 30.0
            self.stable_elapsed = 0.0
        return True

    def stop(self):
        self.motion = None
        self.pending = None
        self.stopped = True
        self.current_realm = None  # frozen between sectors is not a verified position
        self.events.append({'event': 'STOP'})

    def drain_events(self):
        events, self.events = self.events, []
        return events

    def _execute(self, n):
        self.executed = n
        self.target = REALMS[n - 1]
        delta = shortest_turn(self.angle, self.target)
        self.events.append({'event': 'SELECT', 'outer': n, 'realm': self.target,
                            'media': n, 'turn': delta})
        if abs(delta) < 1e-8:
            self.current_realm = self.target
            self.events.append({'event': 'MOVE_DONE', 'realm': self.target})
        else:
            self.current_realm = None
            duration = abs(delta) / self.OUTPUT_DEGREES_PER_SECOND
            self.motion = Motion(self.angle, delta, duration)

    def advance(self, real_seconds):
        if real_seconds < 0:
            raise ValueError('时间不能为负数')
        if self.stopped:
            return
        # Complete an existing move before accepting this tick's stable input.
        # A newly started move never consumes time from before its start.
        if self.motion:
            m = self.motion
            m.elapsed = min(m.duration, m.elapsed + real_seconds * self.speed)
            t = m.elapsed / m.duration
            ease = t * t * (3.0 - 2.0 * t)
            self.angle = m.start + m.delta * ease
            if t >= 1.0:
                self.angle = (m.start + m.delta) % 360.0
                self.motion = None
                self.current_realm = self.target
                self.events.append({'event': 'MOVE_DONE', 'realm': self.target})
                if self.pending is not None:
                    pending, self.pending = self.pending, None
                    if pending != self.executed:
                        self._execute(pending)
        if self.settling:
            self.stable_elapsed += real_seconds  # debounce is always 0.6 real seconds
            if self.stable_elapsed >= self.STABLE_SECONDS:
                self.accepted = self.outer
                if self.motion:
                    self.pending = self.accepted
                    self.events.append({'event': 'QUEUED', 'outer': self.pending})
                elif self.accepted != self.executed:
                    self._execute(self.accepted)
