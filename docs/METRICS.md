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

How much of the damage would be missing without the buffs and reductions of teammates. From the
[Wakfu wiki](https://wakfu.wiki.gg/wiki/Damage) (June 2026):

```
modifier = (1 + DI / 100) × (1 - resistance)
resistance = 1 - 0.8 ^ (flat / 100)      maximum 90 %, flat not below -200
```

For each hit, `extra = damage × (1 - modifier without support ÷ modifier with support)`. When
several people helped, the extra is divided with
[Shapley values](https://en.wikipedia.org/wiki/Shapley_value): the average contribution over every
order in which they could have helped. The parts always add up to the total.

It needs the base % damage inflicted of the attacker and the base resistance of the target, which
the log lacks. Enter the first in Settings, as shown in the character sheet. Resistances per element
come from a bundled copy of the [Wakfu wiki](https://wakfu.wiki.gg/wiki/Category:Monsters), written
by players. Where the wiki gives a range, the middle is used. Few pages have a Spanish name, so an
enemy is only matched by its exact name; for the rest, choose the monster in Settings once. A value
typed by hand wins. Without these data the metric is "not available". Hits without the data are skipped and the covered share is shown. Other modifiers of the game are assumed equal in
both cases, so treat the result as an approximation. It has only been checked with simulated fights.

Do not add this metric to "damage dealt": it is a part of the damage teammates already show.

## Comparing fights

The comparison page warns about different duration (over 50 %), enemies, team, outcome, incomplete
fights and simulated data. It always warns about difficulty, because the log does not contain it.
Global statistics always show the number of fights and warn below 5.
