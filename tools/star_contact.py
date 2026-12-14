"""Where the two half-stars of the Christmas tree skin touch: the antenna angles for characters/christmas stage.json
"antenna_rest_rad", measured instead of read from where the antennas happened to fall.

Each cycle opens both antennas a little (towards upright) and closes them slowly while comparing, at 50 Hz, where each
antenna is with where it is told to be. An antenna pulled ahead of its target is the magnets taking over (capture); an
antenna that stops while its target goes on is touching the other half (contact): its target is set back to where it
stopped, so it never pushes harder than BLOCK_DEG of position error. Each antenna stops on its own, so the pair found
touches mutually.

Safety: all motors are enabled together, so the daemon first pins every target to where it is and nothing jumps (enabling
only the antennas has no such pin). The head and body are held where they rest; any of their joints moving more than
HEAD_GUARD_DEG aborts. No target ever goes more than CAP_DEG inwards past the closed angle found at the start, nor more
than --open-deg outwards. Whatever happens, the antennas are left at the contact found and every motor is disabled.
Needs the daemon running with the motors off (backend/daemon_ctl.sh start); stop it with daemon_ctl.sh stop-awake.

--separate measures the magnets' hold instead, pulling the halves apart only (no target is ever further in than the
contact found at the start): a slow opening at --speed-dps to --open-deg (where each antenna really leaves the other half,
and how far short of its target the magnets keep it), a hold, a gentle close back to contact, then quick pops like a dance
beat (POP_DEG in POP_S: does the star really open, and how late).

--try-open pulls the halves apart in steps (--steps, degrees of target, at most 15), each held STEP_HOLD_S, and stops
climbing at the first step where both antennas are SEPARATED_DEG open; then closes at --speed-dps, gently, to contact.

--from-open: someone opens the antennas by hand as far as the skin allows (motors off) and lets go; once they are still,
the motors are enabled where they are and the antennas close at --speed-dps. Records the widest opening and where the
magnets take over (an antenna running ahead of its target, pulled in), then stops each at contact. The contact comes
from stage.json antenna_rest_rad; no target goes more than CAP_DEG past it.

usage: .venv/bin/python tools/star_contact.py [--cycles 3] [--open-deg 8] [--speed-dps 1.0] [--separate | --try-open | --from-open]
"""

import argparse
import json
import math
import sys
import time

import numpy as np
from reachy_mini import ReachyMini

TICK_S = 0.02
BLOCK_DEG = 0.8  # target further in than the antenna by this much: it is touching
CAPTURE_DEG = 0.7  # antenna further in than its target by this much: the magnets pulled it
CAP_DEG = 2.0  # never a target further in than this past the closed angle at the start
HEAD_GUARD_DEG = 2.0
OPEN_S = 2.0
LEFT_DEG = 0.3  # an antenna this far from contact has left the other half
POP_DEG, POP_S, POP_HOLD_S = 5.0, 0.15, 0.25
HOLD_S = 2.0
NEAR_DEG = 10.0  # the touching rule applies this close to the contact; further out a hanging antenna needs more lag to start
LEASH_DEG = 20.0  # further out the target runs at most this far ahead (a soft motor pulls harder the further behind it is)
STUCK_S = 10.0  # no progress for this long with the leash taut: something is in the way, stop
FAST_DPS, SLOW_FROM_DEG = 5.0, 30.0  # --from-open swings back this fast until this far from the contact
STEP_RAMP_S, STEP_HOLD_S, SEPARATED_DEG = 1.0, 2.0, 5.0


def rad(d):
    return math.radians(d)


class Abort(Exception):
    pass


# Dynamixel position control: PWM ~ (P / 128) x error in 0.088 deg pulses, limit 885: at the antennas' P 200 the pull is full
# at about 50 deg of lag (calculated from the motor's settings, not measured: the antennas' current cannot be read here)
FULL_EFFORT_LAG_DEG = 885 / (200 / 128) * 0.0879
TRACE = []  # (t, target open deg, antenna open deg) of --from-open, kept for the result even on an abort


def separate(mini, a, contact, opening, read, result):
    """Pulling apart only: every target lies between contact and contact + open_deg, outwards."""
    off = lambda ant: np.degrees((ant - contact) * opening)  # degrees open from contact, per antenna

    def close_to_contact():
        """Back to contact at 2 deg/s; each antenna stops where it touches. Never a target past contact."""
        here = read()
        goal, done, t0, last = here.copy(), [False, False], time.monotonic(), time.monotonic()
        while not all(done):
            now = time.monotonic()
            step, last = rad(2.0) * (now - last), now
            for i in range(2):
                if not done[i]:
                    goal[i] -= opening[i] * step
                    if (goal[i] - contact[i]) * -opening[i] >= 0:
                        goal[i], done[i] = contact[i], True
            mini.set_target(antennas=goal.tolist())
            time.sleep(TICK_S)
            ant = read()
            for i in range(2):
                if not done[i] and (goal[i] - ant[i]) * -opening[i] > rad(BLOCK_DEG):
                    goal[i], done[i] = ant[i], True
            if now - t0 > a.open_deg / 2.0 + 5:
                raise Abort("closing took too long")
        mini.set_target(antennas=goal.tolist())
        time.sleep(0.6)

    for c in range(a.cycles):
        # 1. slow opening: where does each antenna leave the other half, and how far behind its target does it stay
        log, t0 = [], time.monotonic()
        while True:
            g_off = min(a.speed_dps * (time.monotonic() - t0), a.open_deg)
            goal = contact + opening * rad(g_off)
            mini.set_target(antennas=goal.tolist())
            time.sleep(TICK_S)
            log.append((g_off, off(read())))
            if g_off >= a.open_deg:
                break
        g = np.array([x[0] for x in log]); p = np.array([x[1] for x in log])
        leave = [float(g[np.argmax(p[:, i] > LEFT_DEG)]) if (p[:, i] > LEFT_DEG).any() else None for i in range(2)]
        lag_at = {str(d): [round(float(d - np.interp(d, g, p[:, i])), 2) for i in range(2)] for d in (1, 2, 3, 4, 6, 8)
                  if d <= a.open_deg}
        # 2. hold open: the steady pull of the magnets at open_deg
        t0, held = time.monotonic(), []
        while time.monotonic() - t0 < HOLD_S:
            time.sleep(TICK_S)
            held.append(off(read()))
        hold_lag = [round(float(a.open_deg - np.mean([h[i] for h in held])), 2) for i in range(2)]
        close_to_contact()
        # 3. pops, like a beat: open POP_DEG in POP_S, hold, back to contact
        pops = []
        for _ in range(2):
            t0, trace = time.monotonic(), []
            while (t := time.monotonic() - t0) < POP_S + POP_HOLD_S:
                g_off = POP_DEG * min(t / POP_S, 1.0)
                mini.set_target(antennas=(contact + opening * rad(g_off)).tolist())
                time.sleep(TICK_S)
                trace.append((t, off(read())))
            t_back, back = time.monotonic(), None
            while (t := time.monotonic() - t_back) < 1.0:  # back in POP_S, eased: the halves meet without a clack
                g_off = POP_DEG * max(0.0, 1 - t / POP_S)
                mini.set_target(antennas=(contact + opening * rad(g_off)).tolist())
                time.sleep(TICK_S)
                o = off(read())
                if back is None and (o < LEFT_DEG).all():
                    back = round(time.monotonic() - t_back, 2)
            close_to_contact()
            tt = np.array([x[0] for x in trace]); pp = np.array([x[1] for x in trace])
            first = lambda i, d: (round(float(tt[np.argmax(pp[:, i] > d)]), 2) if (pp[:, i] > d).any() else None)
            pops.append({"peak_deg": [round(float(pp[:, i].max()), 2) for i in range(2)],
                         "t_1deg_s": [first(i, 1.0) for i in range(2)], "t_4deg_s": [first(i, 4.0) for i in range(2)],
                         "closed_again_s": back})
        cyc = {"cycle": c + 1, "leaves_contact_at_target_deg": leave, "lag_deg_at_target": lag_at,
               "hold_lag_deg": hold_lag, "pops": pops}
        result["cycles"].append(cyc)
        print(json.dumps(cyc), flush=True)


def try_open(mini, a, contact, opening, read, result):
    """Pulling apart only, in steps; every target lies between contact and 15 degrees outwards."""
    off = lambda ant: np.degrees((ant - contact) * opening)
    steps = [float(x) for x in a.steps.split(",")]
    assert all(0 < x <= 15 for x in steps), "steps between 0 and 15 degrees"
    prev, rows = 0.0, []
    for target in steps:
        t0 = time.monotonic()
        while (t := time.monotonic() - t0) < STEP_RAMP_S + STEP_HOLD_S:
            g = prev + (target - prev) * min(t / STEP_RAMP_S, 1.0)
            mini.set_target(antennas=(contact + opening * rad(g)).tolist())
            time.sleep(TICK_S)
            o = off(read())
        prev = target
        row = {"target_deg": target, "open_deg": [round(float(x), 2) for x in o]}
        rows.append(row)
        print(json.dumps(row), flush=True)
        if (o >= SEPARATED_DEG).all():
            break
    result["steps"] = rows
    result["separated"] = bool((o >= SEPARATED_DEG).all())
    # close gently: the target comes back at speed_dps; each antenna stops where it touches; never past contact
    here, goal = read(), None
    goal = contact + opening * rad(prev)
    done, t0, last = [False, False], time.monotonic(), time.monotonic()
    while not all(done):
        now = time.monotonic()
        step, last = rad(a.speed_dps) * (now - last), now
        for i in range(2):
            if not done[i]:
                goal[i] -= opening[i] * step
                if (goal[i] - contact[i]) * -opening[i] >= 0:
                    goal[i], done[i] = contact[i], True
        mini.set_target(antennas=goal.tolist())
        time.sleep(TICK_S)
        ant = read()
        for i in range(2):
            if not done[i] and (goal[i] - ant[i]) * -opening[i] > rad(BLOCK_DEG):
                goal[i], done[i] = ant[i], True
        if now - t0 > prev / a.speed_dps + 10:
            raise Abort("closing took too long")
    mini.set_target(antennas=goal.tolist())
    time.sleep(0.8)
    result["closed_deg"] = [round(float(x), 2) for x in off(read())]


def from_open(mini, a, result):
    """Returns the antennas' final targets (contact, or where they stopped)."""
    from pathlib import Path
    stage = json.loads((Path(__file__).resolve().parents[1] / "characters/christmas/stage.json").read_text())
    contact = np.array(stage["limits"]["antenna_rest_rad"], float)
    opening = -np.sign(contact)
    off = lambda ant: np.degrees((ant - contact) * opening)  # degrees open from contact
    # wait, motors off, for both antennas opened >= 5 degrees and still for 3 s
    print(json.dumps({"waiting": "open both antennas by hand as far as the skin allows, then let go"}), flush=True)
    t0, still_since, last = time.monotonic(), None, None
    while True:
        if time.monotonic() - t0 > a.wait_s:
            result["aborted"] = "nobody opened the antennas: nothing moved"
            return None
        head, ant = (np.array(x, float) for x in mini.get_current_joint_positions())
        o = off(ant)
        if (o >= a.min_open_deg).all() and last is not None and np.abs(o - last).max() < 0.3:
            still_since = still_since or time.monotonic()
            if time.monotonic() - still_since >= 3.0:
                break
        else:
            still_since = None
        last = o
        time.sleep(0.2)
    head0 = head
    result["widest_open_deg"] = [round(float(x), 2) for x in o]
    result["widest_abs_deg"] = np.degrees(ant).round(2).tolist()
    print(json.dumps({"opened": result["widest_open_deg"]}), flush=True)

    def read():
        h, an = (np.array(x, float) for x in mini.get_current_joint_positions())
        if np.abs(h - head0).max() > rad(HEAD_GUARD_DEG):
            raise Abort(f"a head or body joint moved {math.degrees(np.abs(h - head0).max()):.1f} deg")
        return an

    mini.enable_motors()  # all, pinned where they are
    time.sleep(1.0)
    start = read()
    if np.abs(start - ant).max() > rad(1.0):
        raise Abort("the antennas moved when the motors were enabled")
    cap = contact - opening * rad(CAP_DEG)
    goal, done = start.copy(), [False, False]
    capture, stop_at, trace = [None, None], [None, None], TRACE
    best, best_t = off(start).copy(), [time.monotonic()] * 2  # closest to the star so far, and when
    t0 = last = time.monotonic()
    limit_s = max(float(off(start).max()) - SLOW_FROM_DEG, 0) / FAST_DPS + SLOW_FROM_DEG / a.speed_dps + 90
    while not all(done):
        now = time.monotonic()
        dt, last = now - last, now
        an_now = read()
        for i in range(2):
            if not done[i]:
                fast = float(off(goal)[i]) > SLOW_FROM_DEG
                if float(off(an_now)[i]) > NEAR_DEG and float(off(an_now)[i] - off(goal)[i]) >= LEASH_DEG:
                    continue  # leash taut: the target waits for the antenna
                goal[i] -= opening[i] * rad(FAST_DPS if fast else a.speed_dps) * dt
                if (goal[i] - cap[i]) * -opening[i] > 0:
                    goal[i], done[i] = cap[i], True
        mini.set_target(antennas=goal.tolist())
        time.sleep(TICK_S)
        an = read()
        ahead = (an - goal) * -opening  # > 0: the antenna is further in than its target: pulled
        for i in range(2):
            o_i = float(off(an)[i])
            if o_i < best[i] - 1.0:
                best[i], best_t[i] = o_i, now
            if not done[i] and o_i > NEAR_DEG and now - best_t[i] > STUCK_S:
                raise Abort(f"antenna {i} made no progress for {STUCK_S:.0f} s at {o_i:.0f} deg from the star, "
                            f"{math.degrees(-ahead[i]):.0f} deg behind its target: something is in the way")

        trace.append((round(now - t0, 2), off(goal).round(2).tolist(), off(an).round(2).tolist()))
        if len(trace) % 25 == 1:  # every half second
            print(json.dumps({"t": trace[-1][0], "target_open": trace[-1][1], "antenna_open": trace[-1][2]}), flush=True)
        for i in range(2):
            if done[i]:
                continue
            if capture[i] is None and ahead[i] > rad(CAPTURE_DEG):
                capture[i] = {"target_open_deg": round(float(off(goal)[i]), 2), "antenna_open_deg": round(float(off(an)[i]), 2)}
            # touching: near the star, behind its target AND standing still (a soft motor lags while it moves, too)
            back = trace[-26] if len(trace) > 26 else None  # 25 ticks of >= 20 ms: at least half a second ago
            still = back is not None and abs(back[2][i] - float(off(an)[i])) < 0.2
            if float(off(an)[i]) <= NEAR_DEG and -ahead[i] > rad(a.near_lag_deg) and still:
                stop_at[i] = round(float(off(an)[i]), 2)
                goal[i], done[i] = an[i], True
        if now - t0 > limit_s:
            raise Abort("closing took too long")
    mini.set_target(antennas=goal.tolist())
    time.sleep(0.8)
    result.update(capture=capture, stopped_open_deg=stop_at, closed_open_deg=[round(float(x), 2) for x in off(read())],
                  trace_every_10=trace[::10], trace_near=[x for x in trace if min(x[2]) <= 12.0])
    return goal


def to_open(mini, a, result):
    """Opens the star to a.to_open degrees from it, on a leash: the pull grows until the magnets let go (at most
    LEASH_MAX_DEG, then gives up), then the antennas swing out with the target at most SWING_LEASH_DEG ahead."""
    from pathlib import Path
    LEASH0, LEASH_MAX_DEG, LEASH_GROW_DPS, GIVE_UP_S = 6.0, 40.0, 2.0, 5.0
    SWING_LEASH_DEG, SWING_DPS, FREE_DEG = 8.0, 5.0, 5.0
    stage = json.loads((Path(__file__).resolve().parents[1] / "characters/christmas/stage.json").read_text())
    contact = np.array(stage["limits"]["antenna_rest_rad"], float)
    opening = -np.sign(contact)
    off = lambda ant: np.degrees((ant - contact) * opening)
    want = np.array([float(x) for x in a.to_open.split(",")])
    assert (want > 0).all() and (want <= 168).all(), "--to-open between 0 and 168 degrees from the star"
    head0, ant = (np.array(x, float) for x in mini.get_current_joint_positions())

    def read():
        h, an = (np.array(x, float) for x in mini.get_current_joint_positions())
        if np.abs(h - head0).max() > rad(HEAD_GUARD_DEG):
            raise Abort(f"a head or body joint moved {math.degrees(np.abs(h - head0).max()):.1f} deg")
        return an

    mini.enable_motors()  # all, pinned where they are
    time.sleep(1.0)
    start = read()
    if np.abs(start - ant).max() > rad(1.0):
        raise Abort("the antennas moved when the motors were enabled")
    g = off(start).copy()  # target, degrees open
    leash, free, released, maxed_since = np.array([LEASH0, LEASH0]), [False, False], [None, None], [None, None]
    trace, t0, last, arrived = TRACE, time.monotonic(), time.monotonic(), None
    while True:
        now = time.monotonic()
        dt, last = now - last, now
        o = off(read())
        for i in range(2):
            if not free[i] and o[i] - float(off(start)[i]) >= FREE_DEG:
                free[i], released[i] = True, {"t": round(now - t0, 2), "lag_deg": round(float(g[i] - o[i]), 1)}
            lead = SWING_LEASH_DEG if free[i] else leash[i]
            if not free[i]:
                if g[i] - o[i] >= leash[i] - 0.1:
                    leash[i] = min(leash[i] + LEASH_GROW_DPS * dt, LEASH_MAX_DEG)
                if leash[i] >= LEASH_MAX_DEG:
                    maxed_since[i] = maxed_since[i] or now
                    if now - maxed_since[i] > GIVE_UP_S:
                        mini.set_target(antennas=(contact + opening * np.radians(o)).tolist())  # drop the pull
                        raise Abort(f"antenna {i} did not let go of the star with {LEASH_MAX_DEG:.0f} deg of pull")
            g[i] = min(g[i] + SWING_DPS * dt, o[i] + lead, want[i])
        mini.set_target(antennas=(contact + opening * np.radians(g)).tolist())
        time.sleep(TICK_S)
        trace.append((round(now - t0, 2), g.round(2).tolist(), o.round(2).tolist()))
        if len(trace) % 25 == 1:
            print(json.dumps({"t": trace[-1][0], "target_open": trace[-1][1], "antenna_open": trace[-1][2]}), flush=True)
        if (g >= want - 1e-6).all():  # both targets there: friction may leave each a degree or two short
            arrived = arrived or now
            if now - arrived >= 2.0:
                break
        if now - t0 > 120:
            raise Abort("opening took too long")
    time.sleep(0.5)
    result.update(released=released, open_deg=off(read()).round(2).tolist(), trace_every_10=trace[::10])
    return contact + opening * np.radians(g)


def upright(mini, result, ramp_s=1.0, hold_s=5.0):
    """Both antennas targeted straight up (0 rad): ramp ramp_s, hold at most hold_s, then the target drops to where they
    are (no strain left) and the caller disables the motors. Records where they get to."""
    head0, ant = (np.array(x, float) for x in mini.get_current_joint_positions())

    def read():
        h, an = (np.array(x, float) for x in mini.get_current_joint_positions())
        if np.abs(h - head0).max() > rad(HEAD_GUARD_DEG):
            raise Abort(f"a head or body joint moved {math.degrees(np.abs(h - head0).max()):.1f} deg")
        return an

    mini.enable_motors()
    time.sleep(1.0)
    start = read()
    if np.abs(start - ant).max() > rad(1.0):
        raise Abort("the antennas moved when the motors were enabled")
    trace, t0 = TRACE, time.monotonic()
    while (t := time.monotonic() - t0) < ramp_s + hold_s:
        goal = start * max(0.0, 1 - t / ramp_s)
        mini.set_target(antennas=goal.tolist())
        time.sleep(TICK_S)
        an = read()
        trace.append((round(t, 2), np.degrees(goal).round(2).tolist(), np.degrees(an).round(2).tolist()))
        if t > ramp_s and (np.abs(np.degrees(an)) < 2.0).all():
            break  # both upright
    an = read()
    mini.set_target(antennas=an.tolist())  # no strain left
    time.sleep(0.5)
    v = [max(abs(b[2][i] - a[2][i]) / max(b[0] - a[0], 1e-3) for a, b in zip(trace, trace[1:])) for i in range(2)]
    result.update(start_deg=np.degrees(start).round(2).tolist(), end_deg=np.degrees(an).round(2).tolist(),
                  reached_upright=bool((np.abs(np.degrees(an)) < 5.0).all()), fastest_deg_s=[round(x) for x in v],
                  trace_every_5=trace[::5])
    return an


def past_upright(mini, a, result, step_ramp_s=0.5, step_hold_s=2.0, brake_deg=2.0):
    """Targets past upright, in steps, until the star lets go. An antenna more than release_deg from where it started is
    released (the springs alone gave 5-7 deg): its target is set brake_deg beyond where it is, so it stops at once."""
    steps = [float(x) for x in a.past_upright.split(",")]
    assert all(0 < x <= 45 for x in steps), "steps between 0 and 45 degrees past upright"
    release_deg = a.release_deg
    head0, ant = (np.array(x, float) for x in mini.get_current_joint_positions())
    out = -np.sign(ant)  # outwards: from the star through upright

    def read():
        h, an = (np.array(x, float) for x in mini.get_current_joint_positions())
        if np.abs(h - head0).max() > rad(HEAD_GUARD_DEG):
            raise Abort(f"a head or body joint moved {math.degrees(np.abs(h - head0).max()):.1f} deg")
        return an

    mini.enable_motors()
    time.sleep(1.0)
    start = read()
    if np.abs(start - ant).max() > rad(1.0):
        raise Abort("the antennas moved when the motors were enabled")
    moved = lambda an: np.degrees((an - start) * out)  # degrees turned outwards from the closed star
    goal, released, trace, t0 = start.copy(), [None, None], TRACE, time.monotonic()
    prev = start.copy()
    for k in steps:
        target = out * rad(k)  # k degrees past upright, outwards on each side
        frm, ts = goal.copy(), time.monotonic()
        while (t := time.monotonic() - ts) < step_ramp_s + step_hold_s:
            for i in range(2):
                if released[i] is None:
                    goal[i] = frm[i] + (target[i] - frm[i]) * min(t / step_ramp_s, 1.0)
            mini.set_target(antennas=goal.tolist())
            time.sleep(TICK_S)
            an = read()
            m = moved(an)
            for i in range(2):
                if released[i] is None and m[i] > release_deg:
                    goal[i] = an[i] + out[i] * rad(brake_deg)  # brake: the target comes back to just past it
                    released[i] = {"step_past_upright_deg": k, "t": round(time.monotonic() - t0, 2), "at_deg": round(float(m[i]), 1)}
            mini.set_target(antennas=goal.tolist())
            trace.append((round(time.monotonic() - t0, 2), np.degrees(goal).round(1).tolist(), np.degrees(an).round(1).tolist()))
            if all(released):
                break
        lag = np.degrees(np.abs(goal - an))
        row = {"step_past_upright_deg": k, "turned_deg": moved(an).round(1).tolist(), "lag_deg": lag.round(1).tolist(),
               "effort_pct": [round(min(100.0, x / FULL_EFFORT_LAG_DEG * 100)) for x in lag]}
        result.setdefault("steps", []).append(row)
        print(json.dumps(row), flush=True)
        if all(released):
            break
    time.sleep(0.8)
    an = read()
    mini.set_target(antennas=an.tolist())  # hold where they are, no strain, before the motors go off
    time.sleep(0.5)
    result.update(start_deg=np.degrees(start).round(2).tolist(), end_deg=np.degrees(an).round(2).tolist(),
                  released=released, opened=all(r is not None for r in released),
                  overshoot_deg=[round(float(moved(an)[i] - released[i]["at_deg"]), 1) if released[i] else None for i in range(2)],
                  trace_every_5=trace[::5])
    return an


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=3)
    ap.add_argument("--open-deg", type=float, default=8.0)
    ap.add_argument("--speed-dps", type=float, default=1.0)
    ap.add_argument("--separate", action="store_true", help="measure the magnets' hold, pulling apart only")
    ap.add_argument("--try-open", action="store_true", help="pull apart in steps until the star really opens")
    ap.add_argument("--steps", default="10,12,15")
    ap.add_argument("--from-open", action="store_true", help="close from where someone opened them by hand")
    ap.add_argument("--wait-s", type=float, default=300.0)
    ap.add_argument("--near-lag-deg", type=float, default=BLOCK_DEG,
                    help="--from-open: lag that counts as touching near the star (friction there needs more pull)")
    ap.add_argument("--min-open-deg", type=float, default=5.0, help="--from-open: start once both are this far open")
    ap.add_argument("--to-open", default=None, help="open the star to these degrees from it, 'right,left' (at most 168)")
    ap.add_argument("--upright", action="store_true", help="target both antennas straight up for at most 5 s, then let go")
    ap.add_argument("--past-upright", default=None, help="steps of target past upright, degrees, e.g. '5,10,15,20' (at most 45)")
    ap.add_argument("--release-deg", type=float, default=12.0, help="--past-upright: turned this far from the star = released")
    a = ap.parse_args()
    assert 0 < a.open_deg <= 15 and 0 < a.speed_dps <= 3, "keep it small and slow"

    mini = ReachyMini(host="localhost", connection_mode="localhost_only", media_backend="no_media")
    result = {"cycles": [], "aborted": None}
    final = None
    try:
        if a.from_open:
            final = from_open(mini, a, result)
            raise StopIteration
        if a.to_open:
            final = to_open(mini, a, result)
            raise StopIteration
        if a.upright:
            final = upright(mini, result)
            raise StopIteration
        if a.past_upright:
            final = past_upright(mini, a, result)
            raise StopIteration
        head0, ant0 = (np.array(x, float) for x in mini.get_current_joint_positions())
        if min(abs(math.degrees(x)) for x in ant0) < 10:
            raise Abort(f"the star does not look closed at the start: antennas {np.degrees(ant0).round(1).tolist()} deg")
        opening = -np.sign(ant0)  # towards upright opens the star
        cap = ant0 - opening * rad(CAP_DEG)
        final = ant0.copy()
        result["start_deg"] = np.degrees(ant0).round(2).tolist()

        def read():
            head, ant = (np.array(x, float) for x in mini.get_current_joint_positions())
            if np.abs(head - head0).max() > rad(HEAD_GUARD_DEG):
                raise Abort(f"a head or body joint moved {math.degrees(np.abs(head - head0).max()):.1f} deg")
            return ant

        mini.enable_motors()  # all of them: pinned to where they are first
        time.sleep(1.0)
        if np.abs(read() - ant0).max() > rad(1.0):
            raise Abort("the antennas moved when the motors were enabled")

        if a.try_open:
            try_open(mini, a, ant0, opening, read, result)
            final = ant0.copy()
            raise StopIteration
        if a.separate:
            separate(mini, a, ant0, opening, read, result)
            final = ant0.copy()
            raise StopIteration

        for c in range(a.cycles):
            # open, slowly, from where they are
            here = read()
            open_at = ant0 + opening * rad(a.open_deg)
            t0 = time.monotonic()
            while (t := time.monotonic() - t0) < OPEN_S:
                w = 0.5 - 0.5 * math.cos(math.pi * t / OPEN_S)
                mini.set_target(antennas=(here + (open_at - here) * w).tolist())
                time.sleep(TICK_S)
                read()
            mini.set_target(antennas=open_at.tolist())
            time.sleep(0.6)
            # close, slowly, each antenna until it touches (or reaches the cap)
            goal, done = open_at.copy(), [False, False]
            capture, contact, how = [None, None], [None, None], [None, None]
            t0 = last = time.monotonic()
            limit_s = (a.open_deg + CAP_DEG) / a.speed_dps + 5
            while not all(done):
                now = time.monotonic()
                step, last = rad(a.speed_dps) * (now - last), now
                for i in range(2):
                    if not done[i]:
                        goal[i] -= opening[i] * step
                        if (goal[i] - cap[i]) * -opening[i] > 0:
                            goal[i], done[i], how[i] = cap[i], True, "cap"
                mini.set_target(antennas=goal.tolist())
                time.sleep(TICK_S)
                ant = read()
                inward = (goal - ant) * -opening  # > 0: the target is further in than the antenna
                for i in range(2):
                    if done[i]:
                        continue
                    if capture[i] is None and inward[i] < -rad(CAPTURE_DEG):
                        capture[i] = float(goal[i])
                    if inward[i] > rad(BLOCK_DEG):
                        contact[i], done[i], how[i] = float(ant[i]), True, "contact"
                        goal[i] = ant[i]  # stop pushing: hold where it stopped
                if now - t0 > limit_s:
                    raise Abort("closing took too long")
            mini.set_target(antennas=goal.tolist())
            time.sleep(0.5)
            held = read()
            cyc = {"cycle": c + 1, "ended": how,
                   "contact_deg": [None if x is None else round(math.degrees(x), 2) for x in contact],
                   "capture_deg": [None if x is None else round(math.degrees(x), 2) for x in capture],
                   "held_deg": np.degrees(held).round(2).tolist()}
            result["cycles"].append(cyc)
            print(json.dumps(cyc), flush=True)
        found = [[cy["contact_deg"][i] for cy in result["cycles"] if cy["contact_deg"][i] is not None] for i in range(2)]
        if all(found):
            final = np.radians([np.mean(f) for f in found])
            result["contact_mean_rad"] = [round(float(x), 4) for x in final]
            result["contact_mean_deg"] = [round(float(np.mean(f)), 2) for f in found]
            result["contact_spread_deg"] = [round(float(np.ptp(f)), 2) for f in found]
    except StopIteration:
        pass
    except Abort as e:
        result["aborted"] = str(e)
        if TRACE:
            result["trace_every_10"] = TRACE[::10]
    finally:
        try:
            if final is not None:
                mini.set_target(antennas=final.tolist())
                time.sleep(0.8)
        finally:
            mini.disable_motors()
            mini.__exit__(None, None, None)
    print(json.dumps(result), flush=True)
    return 1 if result["aborted"] else 0


if __name__ == "__main__":
    sys.exit(main())
