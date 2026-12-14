"""Opening and closing the Christmas tree's star with the antenna motors, as measured on the robot (tools/star_contact.py,
docs/lab-notebook/m14-christmas.md): a short, strong pull opens it, a slow close lets the magnets seat it.

open:  the targets go to stage star.open_past_upright_deg past upright in star.ramp_s. The magnets and springs hold the
       antennas until the pull is strong enough, then let go at once; an antenna turned more than star.release_deg from
       the seated star has let go, and its target is set star.brake_deg past where it is, so it stops within a few
       degrees. Not let go within star.give_up_s: the pull is dropped and the star stays closed. Hardware: 3 of 3 opened
       in about 0.5 s, overshoot about 2 deg, at about 80 % of the antenna motors' effort (calculated).
close: the targets come back at star.close_fast_dps to star.slow_from_deg from the star, then at star.close_dps, running
       at most star.close_lag_deg ahead (friction at 9-12 deg makes the antennas stick and jump); the magnets take over
       in the last 2 deg. A target goes at most star.close_past_deg past the seated star (the last pull through the
       friction, as in the tested tool); once both are seated it drops to where they are, so nothing presses.
       Hardware: 4 of 4 seated within 0.44 deg, 16-22 s from
       about 15 deg, at 10 % of the effort at most.
Both take mini (an SDK ReachyMini with the motors on) and the stage.json dict; neither moves the head or the body.
"""

import math
import time

import numpy as np


def _cfg(stage):
    s = stage["star"]
    rest = np.array(stage["limits"]["antenna_rest_rad"], float)
    return s, rest, -np.sign(rest)  # outwards: from the star through upright


def antennas(mini):
    return np.array(mini.get_current_joint_positions()[1], float)


def is_closed(mini, stage, tol_deg=1.5):
    _, rest, _ = _cfg(stage)
    return bool((np.degrees(np.abs(antennas(mini) - rest)) < tol_deg).all())


def open_star(mini, stage, tick=0.02, clock=time):
    """True once both antennas have let go; False if the star held (the pull is dropped)."""
    s, rest, out = _cfg(stage)
    start = antennas(mini)
    target = out * math.radians(s["open_past_upright_deg"])
    goal, free, t0 = start.copy(), [False, False], clock.monotonic()
    while True:
        t = clock.monotonic() - t0
        for i in range(2):
            if not free[i]:
                goal[i] = start[i] + (target[i] - start[i]) * min(t / s["ramp_s"], 1.0)
        mini.set_target(antennas=goal.tolist())
        clock.sleep(tick)
        an = antennas(mini)
        turned = np.degrees((an - rest) * out)
        for i in range(2):
            if not free[i] and turned[i] > s["release_deg"]:
                free[i] = True
                goal[i] = an[i] + out[i] * math.radians(s["brake_deg"])
        mini.set_target(antennas=goal.tolist())
        if all(free):
            clock.sleep(0.3)
            return True
        if t > s["ramp_s"] + s["give_up_s"]:
            mini.set_target(antennas=antennas(mini).tolist())  # drop the pull: nothing strains
            return False


def close_star(mini, stage, tick=0.02, clock=time, limit_s=60.0):
    """True when the star is seated again (within 1.5 deg of rest on both sides)."""
    s, rest, out = _cfg(stage)
    off = lambda a: np.degrees((a - rest) * out)  # degrees open from the seated star
    goal = antennas(mini).copy()
    t0 = last = clock.monotonic()
    while clock.monotonic() - t0 < limit_s:
        now = clock.monotonic()
        dt, last = now - last, now
        an = antennas(mini)
        o, g = off(an), off(goal)
        if (np.abs(o) < 1.5).all() and (g <= 0.5).all():
            mini.set_target(antennas=an.tolist())  # seated: hold where they are, nothing presses
            clock.sleep(0.3)
            return True
        past = s.get("close_past_deg", 2.0)
        for i in range(2):
            if g[i] <= -past:
                continue
            speed = s["close_fast_dps"] if g[i] > s["slow_from_deg"] else s["close_dps"]
            if o[i] - g[i] >= s["close_lag_deg"]:
                continue  # the target waits: at most close_lag_deg ahead
            g[i] = max(-past, g[i] - speed * dt)
        goal = rest + out * np.radians(g)
        mini.set_target(antennas=goal.tolist())
        clock.sleep(tick)
    mini.set_target(antennas=antennas(mini).tolist())
    return False


def close_star_fast(mini, stage, duration=2.0, past_deg=2.0, hold_s=1.0, tick=0.02, clock=time, trace=None):
    """The SDK sleep move's way: one smooth (minimum-jerk) move of the targets to past_deg past the seated star in
    duration, held hold_s, then the target drops to where the antennas are. True if seated (within 1.5 deg).
    trace, a list, gets (t, antennas deg open from the star) at each tick."""
    s, rest, out = _cfg(stage)
    off = lambda a: np.degrees((a - rest) * out)
    start = antennas(mini)
    end = rest - out * math.radians(past_deg)
    t0 = clock.monotonic()
    while (t := clock.monotonic() - t0) < duration + hold_s:
        u = min(t / duration, 1.0)
        w = 10 * u ** 3 - 15 * u ** 4 + 6 * u ** 5  # minimum jerk, as goto_target
        mini.set_target(antennas=(start + (end - start) * w).tolist())
        clock.sleep(tick)
        if trace is not None:
            trace.append((round(t, 3), off(antennas(mini)).round(2).tolist()))
    an = antennas(mini)
    mini.set_target(antennas=an.tolist())  # nothing presses
    clock.sleep(0.2)
    return bool((np.abs(off(an)) < 1.5).all())
