# Data source analysis

Based on the logs of one Spanish Steam client, version 1.94, in December 2026: about 40,000 combat
lines and some 30 fights. Anything not listed here has not been checked.

## The files

The game writes plain UTF-8 text with log4j. Files rotate at 1 MB and keep two backups
(`.1`, `.2`).

| Installation | Folder |
|---|---|
| Steam | `<library>\steamapps\common\Wakfu\preferences\logs` (verified) |
| Ankama Launcher | `%APPDATA%\zaap\gamesLogs\wakfu\logs` (reported by other tools, not verified) |

`wakfu.log` holds the combat lines plus the participant list, so it is the preferred source.
`wakfu_chat.log` holds the same combat lines without the list. Lines carry a time but **no date**;
the date comes from the file and from midnight crossings.

Files are opened read-only with sharing flags that let the game rotate and delete them. Only lines
of the combat channel and a few structural ones are parsed. Other chat lines are dropped before
any processing.

## Why this source

| Option | Decision |
|---|---|
| Local log | **Used.** Written by the game for the user, readable without touching the process |
| Memory reading, DLL injection | Rejected: forbidden by the project rules and the game's terms |
| Packet capture | Rejected: clause 5.2.6 and the project rules |
| Screen capture with OCR | Not needed; less precise than the log |
| Official API | None was found for combat data |

## Available directly

- Spell casts with caster, and whether the cast was critical.
- Damage, healing and armor with target, amount and element.
- States and characteristic changes with target, amount and the name of their origin.
- AP, MP and WP changes, deaths, summons, end of a player's turn, end of the fight.
- Participants with their class number and whether the computer controls them (`wakfu.log`).

## Inferred

| Data | How | Where it can fail |
|---|---|---|
| Author of a hit | Last caster, or the known owner of the named state, glyph, trap or aura | Reactions and passives without a name; what cannot be explained stays "unattributed" |
| Teams | Participant list; summons follow their owner | Without the list, from turn endings and who hits whom |
| Rounds | The first player who acts again starts a new round | Delayed or skipped turns |
| Turn starts | First action after the previous turn | Turns without any action |
| Victory or defeat | Reward line, player deaths | Shown as unknown when the signs are missing |
| Net resistance reduction | The log prints the current total of a stacking effect, so only growth counts | Resistance caps are not visible |
| Name of class 20 | Class number seen in the log; "Belíade" as the Spanish name is **unconfirmed** | May need a correction |

## Not available

Enemy health, base resistances and masteries, base damage inflicted, armor absorbed, healing beyond
full health, block and orientation, duration of most effects, difficulty, Stasis level, dungeon,
server and which enemy is the boss. The application says "not available" instead of guessing. The title of a fight is
the enemy that took the most damage per unit.

Fighters with the same name cannot be told apart: they are added together and counted.

## Coverage

In the logs above, 131 of about 40,000 combat lines (0.3 %) were not recognised. They are counted,
with names and numbers removed, on the Data diagnostics page.

Only the Spanish parser exists. English, French and Portuguese clients write different texts, and
no verified samples were available, so those logs are reported as "unknown format".

## Prior art

These projects were read to confirm that the approach is common. No code was copied.

- Nemesis WakfuDamageMeter (GPL-3.0), Portuguese client, reads `wakfu.log`.
- jaacqk/wakfu-meter (no licence stated), French client, infers the author from the last caster.
- Nexus-Hub/Wakfu-Companion (no licence found), reads `wakfu_chat.log`.
- Waksim overlay: no public technical description was found.

## Terms of use

Read in December 2026 from the copy
[published on Steam](https://store.steampowered.com/eula/215080_eula_0). The version on wakfu.com
could not be opened automatically, so check it yourself. This is a reading by non-lawyers.

No clause mentions overlays or log files. Clauses that matter:

| Clause | Subject | Position of this project |
|---|---|---|
| 5.2.1 | No reverse engineering of the client | Nothing is decompiled or inspected |
| 5.2.4 | Not using the client to develop software | **Open risk**: broad wording |
| 5.2.5 | No bots or automation; Ankama may detect programs running alongside | No automation or input. A detection could still flag it |
| 5.2.6 | No interception of the protocol | No network access |
| 5.2.7 | No commercial use | Free project |
| 5.3.2 | No collecting information in the games | **Open risk**: could be read to include combat data |
| 6.8 | No promotion of third-party products in official spaces | Do not advertise it there |
| 13 | Intellectual property | No game assets included |

Ankama has not authorised this project. Asking its support before publishing a release is the only
way to settle the open points.
