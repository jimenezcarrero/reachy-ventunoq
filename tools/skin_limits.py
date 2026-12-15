"""Head and body moves with the Christmas tree skin on, slowly and watched, to measure what the skin allows.

lift: from where the head rests (motors off, limp) to the upright pose (stage.json "rest", relative to the body), in
      --seconds along a minimum-jerk path, held HOLD_S, then back down the same way, then the motors off: the head never
      drops. The body holds the yaw it had; the antennas are not touched (the star stays as it is).
Every tick compares where the head is with where it was told to be (relative to the body, as the skin sees it). An error
over --max-deg or --max-mm means the head is not following (the skin, or a limit): the move stops, the head is held
where it is, then lowered the same slow way. A body joint moving more than BODY_GUARD_DEG also stops it.
turn: the head lifted as in lift (--seconds, the body held), then the body to straight (0) and in steps to each side
      (--steps), back to straight between them, each move TURN_S along a minimum-jerk path, held TURN_HOLD_S; the head stays
      upright on the body. The body more than --max-body-deg behind its target, or the head out as above, stops it: held,
      then back to straight. At the end, straight, the head lowered over --seconds to where it rested, motors off.
head: the head lifted, the body straight; the head held upright HEAD_BASE_S to learn its offset under the skin's weight,
      then for each direction (pitch down/up, roll each way, yaw each way) steps of growing size, each a minimum-jerk move
      from upright at HEAD_DPS, held HEAD_HOLD_S, back to upright. A step the SDK's kinematics cannot reach is skipped. In
      the hold, the head off its target by CONTACT_DEG / CONTACT_MM more than its baseline offset is being stopped (the
      skin): that direction ends there, the last step held cleanly is its limit. During a move, HARD_DEG behind is a hard
      stop. At the end the head is lowered over --seconds, motors off.
Needs the daemon running with the motors off (backend/daemon_ctl.sh start); stop it with daemon_ctl.sh stop-awake.

usage: .venv/bin/python tools/skin_limits.py lift [--seconds 3] [--max-deg 12] [--max-mm 15]
       .venv/bin/python tools/skin_limits.py turn [--seconds 6] [--steps 10,20,30] [--max-body-deg 5]
       .venv/bin/python tools/skin_limits.py head [--seconds 2]
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carol_moves import euler, matrix, rz  # noqa: E402

TICK_S, HOLD_S, BODY_GUARD_DEG = 0.02, 4.0, 2.0
TURN_S, TURN_HOLD_S = 2.0, 1.0
HEAD_BASE_S, HEAD_HOLD_S, HEAD_DPS = 1.5, 0.8, 12.0
CONTACT_DEG, CONTACT_MM, HARD_DEG = 3.0, 4.0, 10.0
# combinations that lower a cheek and swing it forward over the front of the body (seen in a carol, 2026-12-14): the side
# tilt held, the turn in steps. name: (held {axis: degrees}, axis, sign, steps). Roll - = towards her left shoulder.
HEAD_COMBOS = {
    "left cheek: tilt 15 to her left, turn to her right": ({0: -15.0}, 2, -1, [5, 10, 15, 20, 25]),
    "right cheek: tilt 15 to her right, turn to her left": ({0: 15.0}, 2, +1, [5, 10, 15, 20, 25])}
HEAD_STEPS = {  # axis index in rel_pose, sign, steps in degrees
    "pitch down": (1, +1, [3, 6, 9, 12, 15, 18, 21, 24]), "pitch up": (1, -1, [3, 6, 9, 12, 15, 18, 21, 24]),
    "roll right": (0, +1, [3, 6, 9, 12, 15, 18, 21]), "roll left": (0, -1, [3, 6, 9, 12, 15, 18, 21]),
    "yaw left": (2, +1, [5, 10, 15, 20, 25, 30, 35, 40]), "yaw right": (2, -1, [5, 10, 15, 20, 25, 30, 35, 40])}
STAGE = json.loads((Path(__file__).resolve().parents[1] / "characters/christmas/stage.json").read_text())


class Stop(Exception):
    pass


def rel_pose(head, body):
    """[roll, pitch, yaw deg, x, y, z mm] of the head relative to the body."""
    r = rz(-body) @ head[:3, :3]
    return np.concatenate([np.degrees(euler(r)), rz(-body) @ head[:3, 3] * 1000])


def world(rel, body):
    m = np.eye(4)
    m[:3, :3] = rz(body) @ matrix(*np.radians(rel[:3]))
    m[:3, 3] = rz(body) @ (np.asarray(rel[3:]) / 1000)
    return m


def minjerk(u):
    u = min(max(u, 0.0), 1.0)
    return 10 * u ** 3 - 15 * u ** 4 + 6 * u ** 5


def lift(mini, a, out):
    body = float(mini.get_current_joint_positions()[0][0])
    start = rel_pose(np.array(mini.get_current_head_pose()), body)
    r = STAGE["rest"]
    up = np.array([r.get("roll_deg", 0), r.get("pitch_deg", 0), r.get("yaw_deg", 0), 0.0, 0.0, r.get("z_mm", 0)], float)
    out["start"] = start.round(1).tolist()
    out["target"] = up.round(1).tolist()
    trace = out.setdefault("trace", [])
    worst = np.zeros(6)

    def check(goal, t, phase):
        nonlocal worst
        if abs(math.degrees(float(mini.get_current_joint_positions()[0][0]) - body)) > BODY_GUARD_DEG:
            raise Stop("the body turned")
        now = rel_pose(np.array(mini.get_current_head_pose()), body)
        err = now - goal
        worst = np.maximum(worst, np.abs(err))
        trace.append((round(t, 2), phase, now.round(1).tolist(), err.round(1).tolist()))
        if np.abs(err[:3]).max() > a.max_deg or np.abs(err[3:]).max() > a.max_mm:
            raise Stop(f"the head is not following ({phase}): error {err.round(1).tolist()}")
        return now

    def move(frm, to, seconds, phase):
        t0 = time.monotonic()
        while (t := time.monotonic() - t0) < seconds:
            goal = frm + (to - frm) * minjerk(t / seconds)
            mini.set_target(head=world(goal, body), body_yaw=body)
            time.sleep(TICK_S)
            check(goal, t, phase)

    mini.enable_motors()  # every target pinned where it is first
    time.sleep(1.0)
    here = start
    try:
        move(start, up, a.seconds, "lift")
        here = up
        t0 = time.monotonic()
        while (t := time.monotonic() - t0) < HOLD_S:
            mini.set_target(head=world(up, body), body_yaw=body)
            time.sleep(TICK_S)
            check(up, t, "hold")
        held = [x for x in trace if x[1] == "hold"][-50:]
        out["held_mean_error"] = np.mean([x[3] for x in held], axis=0).round(1).tolist()
        out["held_pose"] = np.mean([x[2] for x in held], axis=0).round(1).tolist()
    except Stop as e:
        out["stopped"] = str(e)
        here = rel_pose(np.array(mini.get_current_head_pose()), body)
        mini.set_target(head=world(here, body), body_yaw=body)
        time.sleep(0.5)
    out["worst_error"] = worst.round(1).tolist()
    a.max_deg, a.max_mm = 1e9, 1e9  # going down: never stop half way, just go slowly
    move(here, start, a.lower_s or a.seconds, "lower")
    time.sleep(0.5)


def turn(mini, a, out):
    body0 = float(mini.get_current_joint_positions()[0][0])
    start = rel_pose(np.array(mini.get_current_head_pose()), body0)
    r = STAGE["rest"]
    up = np.array([r.get("roll_deg", 0), r.get("pitch_deg", 0), r.get("yaw_deg", 0), 0.0, 0.0, r.get("z_mm", 0)], float)
    out["start_body_deg"], out["start_head"] = round(math.degrees(body0), 1), start.round(1).tolist()
    trace, steps = out.setdefault("trace", []), out.setdefault("steps", [])
    state = {"body": body0, "rel": start.copy()}

    def tick(rel_goal, body_goal, t, phase, guard=True):
        mini.set_target(head=world(rel_goal, body_goal), body_yaw=body_goal)
        time.sleep(TICK_S)
        body = float(mini.get_current_joint_positions()[0][0])
        rel = rel_pose(np.array(mini.get_current_head_pose()), body)
        state["body"], state["rel"] = body, rel
        b_err, h_err = math.degrees(body - body_goal), rel - rel_goal
        trace.append((round(t, 2), phase, round(math.degrees(body_goal), 1), round(math.degrees(body), 1), h_err.round(1).tolist()))
        if guard and abs(b_err) > a.max_body_deg:
            raise Stop(f"the body is not following ({phase}): {b_err:.1f} deg behind")
        if guard and (np.abs(h_err[:3]).max() > a.max_deg or np.abs(h_err[3:]).max() > a.max_mm):
            raise Stop(f"the head is not following ({phase}): error {h_err.round(1).tolist()}")
        return b_err, h_err

    def move(rel_from, rel_to, b_from, b_to, seconds, phase, guard=True):
        t0 = time.monotonic()
        while (t := time.monotonic() - t0) < seconds:
            u = minjerk(t / seconds)
            tick(rel_from + (rel_to - rel_from) * u, b_from + (b_to - b_from) * u, t, phase, guard)

    mini.enable_motors()  # every target pinned where it is first
    time.sleep(1.0)
    try:
        a.max_deg = max(a.max_deg, 20.0)  # the lift lags up to 10 deg under the skin's weight (measured)
        move(start, up, body0, body0, a.seconds, "lift")
        a.max_deg = 12.0
        move(up, up, body0, 0.0, TURN_S, "to straight")
        here = 0.0
        for k in [float(x) for x in a.steps.split(",")]:
            for side in (k, -k):
                b = math.radians(side)
                move(up, up, here, b, a.turn_s, f"to {side:+.0f}")
                errs = []
                t0 = time.monotonic()
                while (t := time.monotonic() - t0) < TURN_HOLD_S:
                    errs.append(tick(up, b, t, f"hold {side:+.0f}"))
                row = {"body_target_deg": side, "body_deg": round(math.degrees(state["body"]), 1),
                       "body_lag_deg": round(float(np.mean([e[0] for e in errs])), 2),
                       "head_error": np.mean([e[1] for e in errs], axis=0).round(1).tolist()}
                steps.append(row)
                print(json.dumps(row), flush=True)
                move(up, up, b, 0.0, a.turn_s, "back to straight")
                here = 0.0
    except Stop as e:
        out["stopped"] = str(e)
        b = state["body"]
        mini.set_target(head=world(up, b), body_yaw=b)
        time.sleep(0.5)
        move(up, up, b, 0.0, 2 * TURN_S, "stopped: back to straight", guard=False)
    move(up, start, 0.0, 0.0, a.seconds, "lower", guard=False)
    time.sleep(0.5)


def head(mini, a, out):
    from reachy_mini.kinematics.analytical_kinematics import AnalyticalKinematics

    ik = AnalyticalKinematics()
    body = float(mini.get_current_joint_positions()[0][0])
    start = rel_pose(np.array(mini.get_current_head_pose()), body)
    r = STAGE["rest"]
    up = np.array([r.get("roll_deg", 0), r.get("pitch_deg", 0), r.get("yaw_deg", 0), 0.0, 0.0, r.get("z_mm", 0)], float)
    out["start_body_deg"], out["start_head"] = round(math.degrees(body), 1), start.round(1).tolist()
    trace, limits = out.setdefault("trace", []), out.setdefault("limits", {})
    state = {"body": body}

    def tick(goal, b, t, phase):
        mini.set_target(head=world(goal, b), body_yaw=b)
        time.sleep(TICK_S)
        bb = float(mini.get_current_joint_positions()[0][0])
        if abs(math.degrees(bb - b)) > 5.0:
            raise Stop(f"the body turned ({phase})")
        err = rel_pose(np.array(mini.get_current_head_pose()), bb) - goal
        trace.append((round(t, 2), phase, goal.round(1).tolist(), err.round(1).tolist()))
        return err

    def move(frm, to, b_from, b_to, seconds, phase, hard=True):
        t0 = time.monotonic()
        while (t := time.monotonic() - t0) < seconds:
            u = minjerk(t / seconds)
            err = tick(frm + (to - frm) * u, b_from + (b_to - b_from) * u, t, phase)
            if hard and np.abs(err[:3]).max() > HARD_DEG:
                return err
        return None

    mini.enable_motors()
    time.sleep(1.0)
    move(start, up, body, body, a.seconds, "lift", hard=False)
    move(up, up, body, 0.0, TURN_S, "body straight", hard=False)
    b = 0.0
    t0, errs = time.monotonic(), []
    while (t := time.monotonic() - t0) < HEAD_BASE_S:
        errs.append(tick(up, b, t, "baseline"))
    base = np.mean(errs[len(errs) // 2:], axis=0)
    out["baseline_offset"] = base.round(1).tolist()
    try:
        plan = ({k: v for k, v in HEAD_COMBOS.items()} if a.combos else
                {k: ({}, *v) for k, v in HEAD_STEPS.items()})
        for name, (held_axes, axis, sign, steps) in plan.items():
            wanted = [x.strip() for x in a.only.split(";" if ";" in a.only else ",") if x.strip()]
            if wanted and not any(name.startswith(w) for w in wanted):  # by the start of the name (combo names hold commas)
                continue
            t1 = time.monotonic()  # settle upright first: the last direction may have left the head swinging
            while (t := time.monotonic() - t1) < 1.0:
                tick(up, b, t, f"settle before {name}")
            last_ok, why = 0.0, "all steps clean"
            for d in [x for x in steps if (not a.up_to or x <= a.up_to) and x >= a.from_deg]:
                goal = up.copy()
                for ax, v in held_axes.items():
                    goal[ax] += v
                goal[axis] += sign * d
                j = ik.ik(world(goal, b), body_yaw=b)
                if j is None or np.any(np.isnan(j)):
                    why = f"{d} deg out of the robot's reach"
                    break
                seconds = max(0.6, float(np.abs(goal - up)[:3].max()) / HEAD_DPS)
                hard = move(up, goal, b, b, seconds, f"{name} {d}")
                if hard is not None:
                    why = f"{d} deg: hard stop during the move, error {hard.round(1).tolist()}"
                else:
                    t1, held = time.monotonic(), []
                    while (t := time.monotonic() - t1) < HEAD_HOLD_S:
                        held.append(tick(goal, b, t, f"hold {name} {d}"))
                    dev = np.mean(held[len(held) // 2:], axis=0) - base
                    out.setdefault("deviation", {}).setdefault(name, []).append((d, dev.round(1).tolist()))
                    if np.abs(dev[:3]).max() > a.contact_deg or np.abs(dev[3:]).max() > a.contact_mm:
                        why = f"{d} deg: held {dev.round(1).tolist()} off its usual offset"
                    else:
                        last_ok = float(d)
                move(goal, up, b, b, seconds, f"back from {name} {d}", hard=False)
                if last_ok != d:
                    break
            limits[name] = {"clean_up_to_deg": last_ok, "why_it_ended": why}
            print(json.dumps({name: limits[name]}), flush=True)
    except Stop as e:
        out["stopped"] = str(e)
        move(up, up, state["body"], 0.0, TURN_S, "stopped: back to straight", hard=False)
    move(up, start, 0.0, 0.0, a.seconds, "lower", hard=False)
    time.sleep(0.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["lift", "turn", "head"])
    ap.add_argument("--seconds", type=float, default=3.0)
    ap.add_argument("--max-deg", type=float, default=12.0)
    ap.add_argument("--max-mm", type=float, default=15.0)
    ap.add_argument("--steps", default="10,20,30")
    ap.add_argument("--max-body-deg", type=float, default=5.0)
    ap.add_argument("--turn-s", type=float, default=TURN_S, help="turn: seconds per move (the body lags with speed)")
    ap.add_argument("--lower-s", type=float, default=None, help="lift: seconds to lower (default: --seconds)")
    ap.add_argument("--contact-deg", type=float, default=CONTACT_DEG, help="head: off its usual offset by this much = stopped")
    ap.add_argument("--contact-mm", type=float, default=CONTACT_MM)
    ap.add_argument("--only", default="", help="head: these directions only, comma-separated (e.g. 'roll right,roll left')")
    ap.add_argument("--up-to", type=float, default=0.0, help="head: steps up to this size only")
    ap.add_argument("--from-deg", type=float, default=0.0, help="head: steps from this size only")
    ap.add_argument("--combos", action="store_true", help="head: the cheek combinations (HEAD_COMBOS) instead of single axes")
    a = ap.parse_args()
    assert a.seconds >= 2.0, "slowly"
    from reachy_mini import ReachyMini

    mini = ReachyMini(host="localhost", connection_mode="localhost_only", media_backend="no_media")
    out = {"what": a.what}
    try:
        {"lift": lift, "turn": turn, "head": head}[a.what](mini, a, out)
    finally:
        mini.disable_motors()
        mini.__exit__(None, None, None)
    trace = out.pop("trace", [])
    out["trace_every_10"] = trace[::10]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
