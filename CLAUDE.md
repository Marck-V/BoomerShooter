# BoomerShooter

A fast first-person shooter in Godot 4.7 (Forward Plus) with levels built in TrenchBroom through the FuncGodot plugin. The
README describes the game. This file is what to know before changing it: workflows, gotchas and standing decisions.

## Working with the user

- They edit the TrenchBroom maps and the level scenes by hand while you work. Never regenerate or overwrite a map or a
  level scene wholesale. Make surgical text edits (`tools/levelgen/editmap.py`), and re-read a file before editing it.
- If TrenchBroom has the map open it can save its stale copy back over your edit (this happened with a hint text). After
  editing a `.map`, tell them to reload it in TrenchBroom.
- Commit and push only when asked. When they say "commit and push everything", split it into small commits by topic.
- Commit messages start with `feat:`, `fix:`, `refactor:` or `chore:`.
- Test in the game before claiming something works (see Testing). Report what was and wasn't verified.

## Levels and TrenchBroom

- The `.map` in `trenchbroom/maps/` is the level. `scenes/levels/level_01.tscn` is level 1 and `level_02.tscn` is level 2.
  `og_level.tscn` is the original level 1 (with `scripts/utilities/level_manager.gd`), kept for reference and not used
  anywhere.
- Coordinates: 32 map units = 1 m. Map x is Godot z, map y is Godot x, map z is up. A map point (20, -40, 0) is Godot
  (-40, 0, 20).
- Entity definitions live in `trenchbroom/entities/*.tres`, listed in `resources/trenchbroom/my_fgd.tres`. **TrenchBroom
  does not read the project's `trenchbroom/BoomerShooter_entities.fgd`.** It reads its own copy at
  `%APPDATA%\TrenchBroom\games\BoomerShooter\BoomerShooter.fgd`. When you add an entity or a property, update the `.tres`,
  `my_fgd.tres` and the project FGD, and merge the new definition into the `%APPDATA%` copy (keep its base classes such as
  `worldspawn`). Keep a backup of it first.
- Levels extend `LevelBase` (`scripts/levels/level_base.gd`), which rebuilds the map from the `.map` when the level starts
  (`rebuild_at_runtime`), bakes the navigation mesh and puts the player on `info_player_start`. A level's own script
  (`level_01.gd`, `level_02.gd`) only overrides `_level_ready()` for extras, such as level 1's controls window. The user prefers also pressing Build in the editor to see the level
  and place non-TrenchBroom things (the upgrade station, the teleporter), so the scenes contain baked map output and are
  large (about 900 KB). That is intended. A Build rewrites the generated resource names, so its diff is huge.
- Waves: an enemy with a `wave` property is taken out of the scene tree until its `wave_trigger` fires. Doors that are
  shut at level start leave a hole in the navigation mesh, so enemies never walk through them even once open: spawn them
  on the side they need to be on.
- Navigation mesh: cell size and height 0.25 m. `agent_radius` is rounded up to whole cells, so level 2's 0.4 acts as 0.5
  (the bake warns about it). Keep it at least the enemies' body radius (0.35 m), or paths hug posts and corners closer
  than a body fits. Ramps narrower than about 1 m get no mesh at a 0.5 radius.
- Levels hand over through `LevelPortal` (a boss's `next_level`: the Godot Man's in `godot_boss_arena.tscn`, the hand
  boss's as a map property). Leaving a biome uses the tear style (`WorldTear`, amber, fades to amber light) and sets
  `LevelPortal.arrived_by_tear`, which the next level reads to drop the player in through a tear (`level_03.gd`).
- Generator scripts in `tools/levelgen/active/` are temporary scaffolding. Delete a script once its section is done or the
  user starts hand-editing there. Re-running one overwrites hand edits. See `tools/levelgen/README.md`.

## Checkpoints and saves

- Saved runs identify map entities by class and position (`enemy_horde@36.0,0.0,66.1`), not by entity number, so editing the
  map doesn't break them. Moving an entity makes it look new. See `scripts/utilities/checkpoints.gd`.
- Waves that were cleared or started before a checkpoint are not brought back when the level reloads.
- Only the story profile writes `user://checkpoint.res`. Run tests on the dev profile (`GlobalVariables.set_profile(DEV)`)
  so you don't overwrite the user's real save.
- A checkpoint stores its level's scene path, so renaming or moving a level scene stops older saves from resuming.

## Testing

- The Godot editor is driven through the godot-ai MCP tools: `project_run`, `editor_manage` with `game_eval`,
  `editor_screenshot` and `logs_read`.
- Games Claude launches don't take the user's mouse or focus: a hook on `project_run` (`.claude/hooks/agent_run.py`,
  set in `.claude/settings.json`) writes `override.cfg`, and the game reads and deletes it at startup
  (`GlobalVariables._check_agent_run`). The window opens behind theirs, can't take the keyboard, and doesn't grab the
  mouse until they click into it. It still runs and renders at full speed for evals and screenshots. Grab the mouse
  through `GlobalVariables.capture_mouse()`, never by setting `Input.mouse_mode` to captured directly.
- Test enemies, bosses, weapons and effects in `scenes/test_scenes/test_room.tscn` (god mode, empty room). Don't make
  throwaway test scenes. Drive it from `game_eval` through the scene root: `spawn(scene, distance, angle, shielded)`,
  `spawn_horde()`, `build_ramp_course()` (ramps of different widths and slopes for climbing tests), `clear_enemies()`,
  `set_frozen()`, and `damage_log`. `spawn()` needs the full `res://` scene path.
- `game_eval` quirks:
  - It times out after about 8 s, so split long tests.
  - A runtime error in an eval, or a parse error such as an unknown class name, leaves the game stopped at a debugger
    break. Stop and relaunch. Scripts without a `class_name` have to be reached with `load("res://...")`.
  - After adding a script with a `class_name`, run `filesystem_manage` `scan` before launching, or the class isn't known.
  - `Input.action_press` from an eval is missed by `is_action_just_pressed`. Send an `InputEventAction` with
    `Input.parse_input_event`, or use the `input_sequence` op.
  - Read a node that may be freed only after `is_instance_valid`.
- To look at the level, add a `Camera3D` through `game_eval` and take a screenshot.

## Generated assets (Blender)

- Weapon and boss models are built in code, one Blender script per asset in `tools/assetgen/` (`assault_rifle.py`,
  `lightning_gun.py`, `hand_boss.py`). Run headless:
  `"/c/Program Files/Blender Foundation/Blender 5.2/blender.exe" --background --factory-startup --python tools/assetgen/<name>.py`.
  Each writes `models/<name>/<name>.glb` (what Godot uses), plus a `.blend` and preview renders in `art/blender/`
  (gitignored). Scratch scripts that write renders need absolute output paths.
- Show the user concept renders before rebuilding a model, and compare a fix against the committed version (`git show
  HEAD:<file>`) from the views the player actually sees, not only clay renders.
- Level 3's props come from `tools/assetgen/archive_props.py`: one `.glb` per prop with `*-convcolonly` collision boxes and
  no textures. All of them share one atlas and `archive_props_material.tres`, which `ArchiveProp` (`scripts/props/archive_prop.gd`)
  puts on. Books in the Archive are 3D, not the painted `archive/shelf` texture: walls of bays (`archive_bookshelf`,
  `count` wide and `tiers` high, drawn as MultiMeshes) set 0.5 m into plain wood (`archive/shelf_side`). The start room
  and doorways are plain wood.
- Blender's Python has numpy but not PIL (the system Python doesn't have PIL either). `hand_boss.py` has a `montage()` for
  contact sheets.

### Gunmetal texture (`tools/assetgen/gun_metal.py`)

- `gun_metal.texture_metal(objects, [metal, metal_light, copper], out_dir, name, island_margin=..., separate_parts=...)`
  unwraps the gun into one atlas, bakes edge wear and occlusion, paints a 256 px albedo and ORM, and swaps in one
  `GunMetal` material with nearest filtering. The three materials say which faces are dark steel, light steel and copper.
- **Use `separate_parts=True` for new guns.** Guns are built from overlapping loose parts (a trigger sunk into the body,
  a ring around the barrel). Baked as one mesh, every place where parts meet reads as a worn edge or a grimy crevice,
  so it gets a patch of a different colour (this was the "joints don't look uniform" problem on the rifle).
  `separate_parts` bakes each part on its own, with no bake margin, then dilates the maps and draws the material map
  from the UVs. The lightning gun still uses the old bake; switching it changes its look, so ask first.
- Stray colour specks on thin parts (rings, sight posts, trigger tips) mean their UV islands are too thin or too close:
  raise `island_margin` (the rifle uses 0.024), and round off thin tips with a ball instead of a flat cap.
- Check in the game, not only in the preview: reimport the `.glb` (`filesystem_manage` `reimport`), equip the weapon in
  the test room and put a temporary `Camera3D` close to it (near plane 0.003). Joints and thin parts are where problems show.
- Placing a gun in its weapon scene: the model faces +Y in Blender (z up). Its `Model` node uses the basis
  `diag(-s, s, -s)`, so a Blender point (x, y, z) lands at (-s·x, s·z, s·y) in the weapon scene. Line the scene's
  `MuzzleLocation` up with the model's `Muzzle` empty.

## Code conventions

- GDScript with tabs, typed where it is cheap, and comments that explain why.
- Working-tree files are CRLF (`.gitattributes` normalises). When editing programmatically, keep each file's existing line
  endings.
- Enemies extend `EnemyBase` (`scripts/enemies/enemy_base.gd`). Once an enemy has gone after the player it stays in the fight
  within `AGGRO_RANGE` and wakes allies it can see. Don't reintroduce going idle when the player leaves its vision.
- `EnemyBase` also holds what several enemies share: `shake_player_camera()` / `rattle_player_camera()`, the dodge timer and
  `_try_dodge()` (each dodging enemy picks its own direction), stepping up ledges (`move_and_step()`) and staying on the
  navigation mesh. Enemies have no gravity: the navigation mesh is what keeps them on the floor.
- Grunts (`enemy_horde`) use the smooth chase (`smooth_movement`: acceleration, arc turns, leading the player, lanes,
  getting unstuck). Snipers use the older chase in `enemy_states.gd`; the flyer has its own.
- Effects build their glow textures and unshaded materials with `FX.radial_texture()` and `FX.unshaded()`
  (`scripts/utilities/fx.gd`). Use them instead of setting up `GradientTexture2D` / `StandardMaterial3D` by hand.
- Particles are always `GPUParticles3D` with a `ParticleProcessMaterial`, never `CPUParticles3D`: the CPU node is deprecated
  and the GPU one gives more control over how effects look. `FlameParticles.make_emitter()` builds a typical emitter.
  A GPU emitter is culled by its `visibility_aabb`, so size it to where its particles fly.
- Mouse look is applied every rendered frame in `player.gd` (`_process` / `_update_view`) with the head detached from physics
  interpolation, not in the physics tick. Mouse input uses `screen_relative` scaled by `MOUSE_SCALE`, and only while
  `Input.mouse_mode` is captured (Godot then reads raw, unaccelerated mouse input on Windows).
- Key pictures for UI come from `assets/images/Input_Prompts` via `ControlsHint.key_icon(action)`, resolved from the input map.

## Design decisions to keep

- Level 1 is the introduction: the pistol only for the first half, the shield picked up about halfway (then the grapple), and
  the shotgun given after the Godot Man boss. Enemy roster there: grunts (`enemy_horde`), snipers (only after the shield,
  since the parry is their answer) and the boss. The Godot Man summons grunts only.
- The sniper (`enemy_sniper`) charges a laser for 2 s, locks for the last 0.35 s, then fires a beam for 80 damage. A
  parry as it fires kills it; a raised shield stops the beam but shatters. It is dark glass with one red eye (set up in
  code, `_dress()`), the laser comes from the eye, and the eye blazes up over the charge. The laser and beam have a
  parry-yellow core in a red glow (yellow means parryable everywhere); at the lock the core and eye flash yellow. After
  each shot it dashes 3.5-6 m aside with the dodge smear, to a spot it can see the player from. The flyer is the enemy that shoots projectiles. The dodger and melee dodger were cut (old saves map them through `checkpoints.gd` `RENAMED`).
- Weapons and the shield are handed out two ways only: a `weapon_unlock` map entity (`unlocks`, `wave`, `after_wave`; a
  weapon stands on a podium) or a boss reward (`unlocks_on_death` plus a `boss_reward` marker). Order: shotgun after the
  Godot Man, rifle after level 2's arena fight, flamethrower at level 2's key hub, lightning gun at the start of level 3.
  The design is in `docs/design.md`. `docs/` is the user's and Claude's private notes: gitignored, never commit it.
- The level 2 final boss is the giant hand. It has no grab and never summons enemies.
- The shield's hover mode (R: thrown a short way, hovers for 10 s, and ricochets shots that hit it to the nearest enemy)
  is on the base shield for now. It may become its own shield variant with its own upgrades.
- In-game windows use the Windows 95 theme (`resources/themes/Windows95.tres`). The controls window at the start of level 1
  doesn't pause the game. The shield pickup's explanation window does.
