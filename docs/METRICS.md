# Metrics

Quality labels: **observed** (written in the log), **inferred** (deduced by a rule), **estimated**
(a model with user input) and **unknown**. Damage authors are always inferred; see
[the source analysis](DATA_SOURCE_ANALYSIS.md#inferred).

By default a summon counts for its owner. Friendly fire and self damage are kept apart and never
add to "damage dealt".

| Metric | Definition |
|---|---|
| Damage dealt | Sum of the damage to enemies |
| Damage per turn | Damage ÷ own turns. For a team: the sum of its members' values |
| Damage per minute | Damage ÷ seconds between the first and last event × 60 |
| Direct / indirect | Indirect comes from states, glyphs, traps and auras rather than the cast itself |
| Damage per cast | Damage ÷ casts |
| Critical hits | Hits that belong to a critical cast ÷ hits. The log marks the cast, not the hit |
| Damage taken | Sum of the damage received, from any source |
| Healing | Sum of the healing done. Healing beyond full health is not visible |
| Armor | Armor given. How much was absorbed is not visible |
| AP and MP given / removed | Points given to allies / removed from enemies |

## Resistance reduction and buffs

The log prints the **current total** of a stacking effect. "-100, -200, -300" is one effect that
grew to 300, not 600. For each target, author, effect and element:

```
gain = max(0, new value - previous active value)
net points = Σ gain
points applied = Σ printed value
```

A repeated or smaller value counts as a refresh. "Exposure" is points × turns and only includes
effects whose end was seen. "Defensive support" and "offensive buffs" use the same rule with
resistance given and % damage given to allies. An effect on oneself is not support.

These metrics measure points, not usefulness: 100 points on a target nobody hits count the same.

## Damage from support (estimate)

How much of the damage would be missing without the buffs and reductions of teammates. The Support
tab of the summary shows it per attacker, per supporter and per way of helping. From the
[Wakfu wiki](https://wakfu.wiki.gg/wiki/Damage):

```
modifier = (1 + DI / 100) × 0.8 ^ (-removed resistance / 100)      at most 200 points removed
```

The base resistance of the target multiplies both the real and the unsupported damage, so it
cancels out and is not needed. For each hit, `extra = damage × (1 - modifier without support ÷
modifier with support)`. When several effects helped, the extra is divided with
[Shapley values](https://en.wikipedia.org/wiki/Shapley_value): the average contribution over every
order in which they could have been applied. The parts always add up to the total.

What it assumes:

- The base % damage inflicted of each attacker is entered in Settings, as shown in the character
  sheet. When it is missing 0 % is used, which makes the damage inflicted part too high, and a
  warning is shown.
- The log rarely says when an effect ends. It counts until the fighter in whose turn it was last
  printed starts another turn. Most of these effects last one turn; longer ones are undercounted.
- Effects that only one class can cause (`_CLASS_EFFECTS` in `analytics/engine.py`) are credited to
  that class when there is exactly one in the team.
- Enemies that share a name are treated as one.
- Bonuses to critical hit, mastery or AP are left out.

It has been compared with simulated fights only, so treat it as an approximation.

Monster resistances, from a bundled copy of the
[wiki](https://wakfu.wiki.gg/wiki/Category:Monsters), are shown in the Enemies tab for information.

Do not add this metric to "damage dealt": it is a part of the damage teammates already show.

## Comparing fights

The comparison page warns about different duration (over 50 %), enemies, team, outcome, incomplete
fights and simulated data. It always warns about difficulty, because the log does not contain it.
Global statistics always show the number of fights and warn below 5.
