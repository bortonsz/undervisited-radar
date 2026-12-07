#!/usr/bin/env python3
"""Undervisited Radar: rank the Roblox games most likely to break out.

Reads every snapshot in MAKEFUN_INPUT_DIR (default /input) and writes a
ranked shortlist to MAKEFUN_OUTPUT_DIR (default /output), one <id>.out per
<input> <id>.in. A breakout is an eligible game (under 25,000 total visits)
whose visits reach 100,000 within 30 days after the snapshot.

Model (fitted and checked on the 12 public practice snapshots):
  * Games released more than 60 days ago never break out in the practice
    data (0 of 868 eligible games), so they are filtered out.
  * The core signal is smooth exponential growth: a log-linear fit of the
    14 daily visit counts (nonzero days only) gives a slope and an R^2.
    The last-3-day level is extrapolated 30 days forward with the growth
    rate decaying 3% a day; log(forecast / visits-still-needed) feeds a
    one-feature logistic model.
  * Spike trap: when the last days sit far above the log-trend fitted to
    the first 11 days, the game is a one-day spike that fades, so the
    early trend's level and slope are used instead.
  * New launches (5 or fewer nonzero days) have too little history for a
    fit; they are lottery tickets with a small probability scaled by
    their recent level, ranked below the smooth growers.
  * Quality (favorites share and session length) multiplies the
    probability modestly; a noisy log-fit (R^2 < 0.5) halves it.
  * Week type is read off the established games: in weeks where nothing
    breaks out, the big games' total daily visits fall ~19% from the
    first to the last day, against ~flat-or-rising in breakout weeks.
    Below a ratio of 0.88 the answer is an empty list. Otherwise the
    list length follows the expected number of breakouts, with a prior
    of 3 / 5 / 13 for quiet / normal / viral weeks, capped at 10.

Standard library only, no network, deterministic (ties break by id).
"""

import json
import math
import os
import sys

INPUT_DIR = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
OUTPUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")

ELIGIBLE_MAX = 25000
BREAKOUT_TARGET = 100000
MAX_AGE_DAYS = 60
EMPTY_WEEK_RATIO = 0.88
LOGIT_INTERCEPT = -1.064434
LOGIT_SLOPE = 3.260574
GROWTH_DECAY = 0.97
MAX_PICKS = 10


def log_fit(values):
    """Log-linear fit of the nonzero values.

    Returns (slope_per_day, r_squared, nonzero_count). The x-coordinate
    is the day index, so the fit extrapolates naturally to later days.
    """
    xs = []
    ys = []
    for i, v in enumerate(values):
        if v > 0:
            xs.append(i)
            ys.append(math.log(v))
    n = len(xs)
    if n < 2:
        return 0.0, 0.0, n
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (my + slope * (x - mx))) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return slope, r2, n


def trend_at(values, day):
    """Value the log-linear fit of `values` predicts for `day`."""
    slope, _, n = log_fit(values)
    if n == 0:
        return 1.0
    xs = [i for i, v in enumerate(values) if v > 0]
    ys = [math.log(v) for v in values if v > 0]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    return math.exp(my + slope * (day - mx))


def forecast_30d(level, slope):
    """Sum of the next 30 daily visits, starting at `level` and growing
    at `slope` per day with the growth rate decaying 3% a day."""
    total = 0.0
    day_level = max(1.0, level)
    rate = max(0.0, min(0.30, slope))
    for k in range(30):
        total += day_level
        day_level *= 1.0 + rate * (GROWTH_DECAY ** k)
    return total


def score_game(game):
    """Breakout probability for one eligible game, or None to skip it."""
    if game.get("visits", 0) >= ELIGIBLE_MAX:
        return None
    if game.get("days_since_release", 0) > MAX_AGE_DAYS:
        return None
    daily = game.get("daily_visits") or []
    if not daily:
        return None
    slope, r2, nz = log_fit(daily)
    last3 = sum(daily[-3:]) / 3.0
    visits = game.get("visits", 0)
    fav = game.get("favorites", 0) / max(1, visits)
    sess = game.get("avg_session_min", 0) or 0

    if nz <= 5:
        # New launch: too little history for a trend; a lottery ticket
        # whose chance scales with its recent daily level.
        return 0.06 * min(1.0, last3 / 500.0)

    # Spike trap: recent days far above the first-11-days trend are a
    # one-day spike that fades; fall back to the early trend.
    early_slope, _, early_nz = log_fit(daily[:11])
    if early_nz >= 3:
        predicted = trend_at(daily[:11], 13)
        if last3 > 2.5 * max(1.0, predicted):
            slope = max(0.0, min(0.30, early_slope))
            last3 = max(1.0, predicted)

    need = max(1, BREAKOUT_TARGET - visits)
    future = forecast_30d(last3, slope)
    x = math.log(max(1.0, future) / need)
    z = LOGIT_INTERCEPT + LOGIT_SLOPE * x
    p = 1.0 / (1.0 + math.exp(-z))
    if r2 < 0.5:
        p *= 0.5
    # Staying power shows, noisily, in favorites share and session
    # length; it multiplies the probability modestly.
    p *= (0.7 + fav * 4.0) * (0.8 + min(sess, 25) / 25.0)
    return min(p, 0.99)


def rank_snapshot(games):
    """Return the ranked list of game ids for one snapshot."""
    ineligible = [g for g in games if g.get("visits", 0) >= ELIGIBLE_MAX]
    ineligible = [g for g in ineligible if g.get("daily_visits")]
    if ineligible:
        first = sum(g["daily_visits"][0] for g in ineligible)
        last = sum(g["daily_visits"][-1] for g in ineligible)
        week_ratio = last / max(1, first)
    else:
        week_ratio = 1.0
    if week_ratio < EMPTY_WEEK_RATIO:
        return []

    scored = []
    for game in games:
        p = score_game(game)
        if p is not None:
            scored.append((p, game["id"]))
    if not scored:
        return []
    scored.sort(key=lambda item: (-item[0], item[1]))

    prior = 3 if week_ratio < 1.05 else (5 if week_ratio < 1.30 else 13)
    expected = max(sum(p for p, _ in scored), float(prior))
    length = min(MAX_PICKS, max(1, round(expected)))
    return [game_id for _, game_id in scored[:length]]


def run_case(in_path, out_path):
    try:
        with open(in_path, "r", encoding="utf-8") as f:
            snapshot = json.load(f)
        games = snapshot.get("games", [])
        if not isinstance(games, list):
            games = []
        ranked = rank_snapshot(games)
    except Exception:
        # A malformed snapshot must still yield a valid answer.
        ranked = []
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ranked": ranked}) + "\n")


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    try:
        names = sorted(os.listdir(INPUT_DIR))
    except OSError:
        return 0
    for name in names:
        if not name.endswith(".in"):
            continue
        case_id = name[:-3]
        run_case(os.path.join(INPUT_DIR, name),
                 os.path.join(OUTPUT_DIR, case_id + ".out"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
