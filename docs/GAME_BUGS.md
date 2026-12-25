# Bugs of the original game

Notes for a possible side project. The editor does not fix these. Found by reading the disassembly of everything8215 (GPL-3.0) and the 1.1 ROM. "Run" means that the
ROM's own routine was run in `simulator/` and showed the fault. "Read" means it was only read in the code.
Addresses are in the 1.1 ROM unless they begin with `@`, which are labels of the disassembly.
No fix has been tried yet.

**What counts as a bug:** the game goes against its own data (an item that says it protects, but does not), loses or
damages something, or does the opposite of what the player is told. Code that only looks as if something else was
meant is not a bug, and stays as it is. (Decided with the user after the test of sap)

## Broken, and shown

Except for Venom, none has been seen in the game yet.

| Bug | Where | Proof | Fix |
|---|---|---|---|
| Aim from the first place in the party has hit chance 62 instead of 255: 255 x 5/4 is cut to 8 bits | `Cmd_0c`, `0x1E83E` | Run | Aim sets 200 |
| "Hits fully from the back row" is never cleared when the weapon changes, and is saved | End of `UpdateCharStats`, `0x19D90` | Run | Write the bit both ways |
| Only the first monster hit by a group spell remembers its element, so the others do not react | `AddRetal`, `0x1B2DD` | Run | Clear `$3600` after the loop |
| Sylph costs no MP unless Rydia is in the first place | `$03:DB40` | Run | `ldx $e3` before `SummonFailed` |
| Cure4 on herself misses when Asura lacks 16,384 HP or more, as bit 14 means a miss | `$03:D43C` | Run | Limit the amount |
| Venom and Poison ignore immunity | `_da34`, `$03:DA44` | Seen in the game by the user, known | Test `$272b` |
| Stolen weapons cast the wrong spell (85 of 96), mostly instant death | `$03:EB29` | Run | Keep `$289f` of the first load |
| Item duplication: an empty bag slot is swapped with a hand | `$02:B22B` | Read, known | `$05` to `$3E`. `$01:C14F` heals old saves |
| Exchanging a treasure with the same item leaves an invisible one with a count of 0. Equipping it gives 255, selling it pays 65,536 times | `$01:D7A6` | Run (the invisible item) | `9E 29` to `80 18` |
| Money can pass 9,999,999 when selling, and wraps at 16,777,216 | `$01:CA36` | Run | Compare 24 bits |
| After 64 doors without the world map, the way back to the world is overwritten | `$00:9ACD` | Run | Move the entries, keep the first |
| After a battle alone, the wrong member is cured, and a fallen one lives with 0 HP | `$00:E4C3` | Run | Compare with the fighter's place |

**Monsters without evade** goes against their own data too, but fixing it makes most of the game harder, so it is an
option of its own.

| Bug | Where | Proof | Fix |
|---|---|---|---|
| 195 of 224 monsters lose their evade and magic evade when a battle starts | `init.asm`, `ai.asm` 495 | Run, known | Store in `$2023` and `$2029` |

Monsters below the party's level would then choose command `$E4` (run away), which `ExecCmd` turns into doing
nothing. The fix has to deal with that check in `GetMonsterAttack` too.

## Not shown yet

Only read in the code, or not clear that it is wrong. None goes into the patch before it is seen in the game.

| Bug | Where | Proof | Fix |
|---|---|---|---|
| A "very weak" element is never taken away again (Rubicant's cloak, the last Elements) | `$03:B804` | Run | Clear `$2021,x` |
| Sleep and paralysis last 48 ticks at 63 will, but 300 at 64. Monsters wrap at level 54 | `TimerDur_04`, `$03:9EDC` | Run | 16-bit shift |
| Adamant armor makes weak to fire and ice, and immunities add to defense | `equip.asm` 224, 745 | Read, known | `stx $a9`, and more |
| After Cindy revives a sister, scripts still think she is gone | `attack.asm` 630 | Read | Copy `$29b1` to `$29ad` |
| Money found in chests or events can pass 9,999,999 | `trigger.asm` 360 | Read | Compare 24 bits |
| More than 20 arrows in a hand become up to 198 in battle | `$02:B276`, `$02:B27B` | Read | `BD`, `B0` |
| Arrows over 99 are lost when put back in battle | `btlgfx/menu.asm` 470 | Read | Leave the rest |
| Armor cannot be changed after taking off 99 arrows, until the menu is opened again | `menu/equip.asm` | Read | Set `$e3` |
| MP can go below 0 when a direction and A are pressed at once in the magic menu | `menu/magic.asm` 254 | Read | Look up the cost again |
| An exit with no room remembered reads the memory before the list | `$00:8184` | Read | Do nothing at 0 |
| Rydia can learn Sylph twice | `$00:E7ED` | Read | Stop if she knows it |
| A vehicle in another world blocks the hovercraft and chocobo | `move.asm` 583 | Read | Compare the worlds |

## Only in edited games

The original never gets there. The editor can prevent these, or the patch can.

| Bug | Where | Proof | Fix |
|---|---|---|---|
| The way back forgets if a room is above 255 | `$00:9ACD`, `$00:8184`, `$01:CD3C` | Run | Bit 5 of the column |
| An event that adds a sixth member damages those who left | `event.asm` 853 | Read | Stop after five |
| The black chocobo flies for ever if its home is no forest | `vehicle.asm` 416 | Read | Land when it comes home |
| "No" skips too far if "Yes" has no steps | `event.asm` 469 | Read | No `inx` |
| A guarded chest without an item starts the wrong battle | `trigger.asm` 283 | Read | Keep the battle |

## Commands that the US version cut

All of the code is there. The names are "Dummy" (5 letters fit), and messages `$09, $0F, $10, $12, $13, $36, $39`
and `$3A` are only "D". Salve loses the potion and fails with exactly one Cure1 (Run, `$03:A7E6`). The rest was read:
Focus stays on after berserk or charm (`0x1AB2F`), Regen heals nobody if the first place is empty (`0x1AAB3`) and
ends only with FuSoYa, and the message of Recall is never shown (`0x1EA67`). Cry has almost no effect.

## Not bugs

Left as they are, because they only rest on a guess at what was meant, or nobody would notice:

- Sap always lasts 30 ticks, although the code works out a number from wisdom and will first. Tested in a battle.
- The bonus of the first place against magic goes by the attacker, and against weapons by the target.
- Heal cancels the command of a pig, and not of someone charmed.
- A hit cannot add a status to someone with certain other ones.
- The odds of an ambush look at 3 of 8 monsters.
- Jump and slow petrification handle the timers of others. Nothing of it is seen.

## Claims that were wrong

- "A battle stops when poison kills a monster between two hits." In 144 tries in 4 battles the hit always came first.
- "Attacking a monster that was petrified slowly never ends." The battle ends as it should.
