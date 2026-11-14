# Baseline design rules

One system for every screen. The values live in `ios/Baseline/Design/Theme.swift`; this page says what each one is for. A new screen uses these and nothing else. If it needs something that isn't here, add it here first.

The audit behind these rules (13 Nov 2026) used the checklist in [avoid-ai-design](https://github.com/funboy322/avoid-ai-design): replace defaults nobody chose with decisions. Decision 059 records what changed.

## What the athlete chose

These are choices, not defaults to revisit:
- **Inter** for all text (decision 036).
- **The night sky:** a dark ground with warm white ink.
- **Cream** for actions and **coral** for anything that should feel hard. Coral is a meaning, not decoration.
- **The coach is a warm lamp**, never a sparkle or a robot.

## Type

| Style | Size, weight | For |
|---|---|---|
| `title` | 28, medium | A screen's title, and Today's greeting |
| `title2` | 20, medium | A session or card title |
| `headline` | 16, semibold | A heading inside a section |
| `body` | 16, regular | Reading text and button labels |
| `label` | 14, semibold | Short labels such as "Up next" or "Coach", and values to notice |
| `callout` | 14, regular | Secondary lines such as dates, durations, and cues |
| `caption` | 12, regular | Notes and chart axes |
| `small` | 11, medium | Tiny labels inside dense charts, never sentences |

Rules:
- **Weights:** regular, medium, and semibold. Never bold, and never italic.
- **Emphasis:** a word stands out through the scale (a number in `figure`, a name in `label`), never by painting one word.
- **Sentence case** everywhere. No tracked ALL-CAPS labels.
- **Labels only when they add information.** A label that repeats its content goes.
- **Separators:** prefer a comma ("Sunday, 2 h"). Keep a middle dot only where two different kinds of fact meet ("Primary goal · Cycling").

## Spacing

The scale is 4, 8, 12, 16, 24, 32, 48 (`Spacing.xs` to `Spacing.xxxl`).
- **Page margin:** 20 (`Spacing.page`) on every screen.
- **Between sections on a page:** 24.
- **Inside a block:** 8 or 12.
- **No off-scale values** such as `Spacing.l + 4`. If a gap needs to differ, it's a different step on the scale.

## Shape

Radius depends on what something is:
- **Form controls** (buttons, fields, chips) are nearly square: 4.
- **Surfaces that hold content** (cards, callouts, the coach's line on Today) are 12.
- **Things that float** (the tab bar, the coach lamp, small pill actions such as Mark done) are fully round.

Cards are a translucent fill with no outline. Never put a colored stripe down the side of a card or row; a sport is marked with a dot in its color. Never put an icon in a tinted square.

## Motion

- **Every motion answers something the person did:** a tap, a save, a reply arriving.
- **The one exception** is a screen's first draw: lines and bars rising into place.
- **Ambient loops:** none, except the sky's faint stars.
- **Nothing overshoots.** Use `Motion.quick` (0.18 s) for selection, `Motion.standard` (0.35 s) for things moving or changing size, and `Motion.entrance` (0.55 s) for a first draw.
- **Reduced motion** is honored everywhere: things change state without travelling.

Signature moments:
- **Mark done** closes into a circle while saving, then draws a tick, with a success haptic. Only then does the screen move on.
- **The coach lamp** brightens under a finger, breathes only while the coach is working, and follows your voice while listening.
- **A workout block** opens a callout when touched. A tap anywhere else closes it.

## Words

- **Today's greeting** fits the day (a hard session, an easy one, rest, done) and holds still through the day. It uses the athlete's first name.
- **Cues are one short instruction:** "Easy. You could hold a conversation." Never add reassurance on top, such as "Walk breaks are fine."
- **Numbers come from the plan or recorded training.** The interface never invents a number to look busy.
