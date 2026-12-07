[![make.fun · Undervisited Radar](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/bortonsz/undervisited-radar/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/bortonsz/undervisited-radar/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar

An offline ranker for make.fun's "Undervisited Radar: Rank the Next Roblox
Breakout" bounty. It reads one snapshot of Roblox game records and writes a
ranked shortlist of the games under 25,000 total visits most likely to pass
100,000 visits within the following 30 days.

## Run

```sh
python3 main.py
```

It scans `MAKEFUN_INPUT_DIR` (default `/input`) for `*.in` snapshots and
writes `{"ranked": [...]}` to `MAKEFUN_OUTPUT_DIR` (default `/output`) as
`<id>.out`. Python 3.13, standard library only, no network, deterministic.

## Model

- **Age filter.** Games released more than 60 days ago are skipped: in the
  12 public practice snapshots, none of the 868 eligible older games ever
  broke out.
- **Smooth exponential growth.** A log-linear fit of the 14 daily visit
  counts (nonzero days only) gives a slope and an R². The last-3-day level
  is extrapolated 30 days forward with growth decaying 3% a day, and
  log(forecast / visits-still-needed) feeds a one-feature logistic model.
- **Spike trap.** When the last days sit far above the log-trend fitted to
  the first 11 days, the game is a one-day spike that fades, so the early
  trend's level and slope are used instead.
- **New launches.** With 5 or fewer nonzero days there is too little
  history for a trend; they are lottery tickets with a small probability
  scaled by recent daily level, ranked below the smooth growers.
- **Staying power.** Favorites share and session length multiply the
  probability modestly; a noisy log-fit (R² < 0.5) halves it.
- **Week type and list length.** In weeks where nothing breaks out, the
  established games' total daily visits fall ~19% from the first to the
  last day, against flat-or-rising in breakout weeks. Below a ratio of
  0.88 the answer is an empty list. Otherwise the list length follows the
  expected number of breakouts, with a prior of 3 / 5 / 13 for quiet /
  normal / viral weeks, capped at 10.

Checked on the 12 public practice snapshots plus the brief's example:
13/13 pass the local grade (100 points), mean checker score 0.725.
