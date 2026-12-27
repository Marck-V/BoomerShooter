extends Area3D

# A TrenchBroom point entity ("weapon_unlock") that hands the player something to keep: the shield or a weapon (`unlocks`:
# shield, shotgun, rifle, flamethrower or lightning). Taking it works the same either way: walk up to it, press interact,
# and it is unlocked (GlobalVariables.unlock, saved with the profile, so dying afterwards keeps it), a checkpoint remembers
# that it is gone, and the wave named in `wave` starts (a wave_trigger with manual = 1), so an ambush can begin the moment
# it is taken.
# - The shield floats and spins in the open, and taking it opens a window on how to use it (the game pauses).
# - A weapon stands on the podium the bosses' rewards use (WeaponPickup), and taking it shows the "ACQUIRED" note.
# With `after_wave` set it stays hidden until that wave is cleared, then appears (a weapon's podium rises out of the floor).
# With `equip` = 1 a weapon goes straight into the player's hands, so an ambush started by `wave` meets it (level 3's
# lightning gun: a horde comes through the door the moment it is taken, and chaining bolts through it teaches what the
# gun is for).

const ShieldModel = preload("res://scripts/player/shield_model.gd")
const PICKUP_RADIUS := 1.6
const KEY_PICTURE_SIZE := 36.0     # the key pictures in the how-to window
const MODEL_SCALE := 0.9
const SPIN_SPEED := 1.4
const BOB_HEIGHT := 0.12
const BOB_SPEED := 2.0
const WINDOW_THEME: Theme = preload("res://resources/themes/Windows95.tres")
const KEY_CATCHER := preload("res://scripts/levels/window_key_catcher.gd")

@export var wave := ""
@export var unlocks := "shield"
@export var after_wave := ""
@export var equip: int = 0

var model: Node3D
var time := 0.0
var player_inside := false
var taken := false


func _ready() -> void:
	collision_layer = 0
	collision_mask = PhysicsLayers.PLAYER
	body_entered.connect(_on_body_entered)
	body_exited.connect(_on_body_exited)
	# A map entity gets its properties after _ready, and a checkpoint may still remove it: wait for the map build and
	# the restore to finish, as the wave triggers do
	for i in 3:
		await get_tree().process_frame
	if not is_inside_tree():
		return
	if after_wave.is_empty() or Checkpoints.is_wave_done(after_wave):
		# (A wave begun before the checkpoint the run came back to never brings its enemies back, so it can't be cleared:
		# it counts as done)
		_appear(false)
		return
	for trigger in get_tree().current_scene.find_children("*", "Area3D", true, false):
		if trigger.has_signal("cleared") and "wave" in trigger and trigger.wave == after_wave:
			trigger.cleared.connect(_appear.bind(true), CONNECT_ONE_SHOT)
			return
	push_warning("%s: no wave_trigger has the wave \"%s\", so it appears straight away" % [name, after_wave])
	_appear(false)


func _appear(rise: bool) -> void:
	if unlocks == "shield":
		_build_shield()
		return
	var pickup := WeaponPickup.new()
	pickup.weapon_id = unlocks
	pickup.model_path = WeaponPickup.MODELS.get(unlocks, "")
	pickup.rise = rise
	pickup.equip = equip == 1
	add_child(pickup)
	pickup.global_position = _floor_below()
	pickup.taken.connect(_on_weapon_taken)


func _on_weapon_taken() -> void:
	taken = true
	Checkpoints.mark_gone(self)
	_start_wave()


# The podium stands on the floor under the entity, wherever in the air it was placed
func _floor_below() -> Vector3:
	var from := global_position + Vector3.UP * 0.5
	var query := PhysicsRayQueryParameters3D.create(from, from + Vector3.DOWN * 20.0, PhysicsLayers.ENVIRONMENT)
	var hit := get_world_3d().direct_space_state.intersect_ray(query)
	return hit["position"] if hit else global_position


func _start_wave() -> void:
	if wave.is_empty():
		return
	for trigger in get_tree().current_scene.find_children("*", "Area3D", true, false):
		if trigger.has_method("start") and "wave" in trigger and trigger.wave == wave:
			trigger.start()


func _build_shield() -> void:
	var shape := CollisionShape3D.new()
	var sphere := SphereShape3D.new()
	sphere.radius = PICKUP_RADIUS
	shape.shape = sphere
	add_child(shape)

	# The shield stands on its edge so its front faces sideways and turns like a coin
	var pivot := Node3D.new()
	add_child(pivot)
	model = pivot
	var shield := ShieldModel.build()
	shield.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	shield.scale = Vector3.ONE * MODEL_SCALE
	pivot.add_child(shield)

	var light := OmniLight3D.new()
	light.light_color = Color(0.5, 0.95, 1.0)
	light.light_energy = 3.0
	light.omni_range = 8.0
	add_child(light)


func _process(delta: float) -> void:
	if player_inside and not taken and Input.is_action_just_pressed("interact"):
		_take()
		return
	time += delta
	if model:
		model.rotate_y(delta * SPIN_SPEED)
		model.position.y = sin(time * BOB_SPEED) * BOB_HEIGHT


func _on_body_entered(body: Node3D) -> void:
	if body.is_in_group("Player") and not taken:
		player_inside = true
		InteractPrompt.show_prompt(get_tree(), "Take the shield")


func _on_body_exited(body: Node3D) -> void:
	if body.is_in_group("Player"):
		player_inside = false
		InteractPrompt.hide_prompt(get_tree())


func _take() -> void:
	taken = true
	player_inside = false
	InteractPrompt.hide_prompt(get_tree())
	set_deferred("monitoring", false)
	GlobalVariables.unlock(unlocks)
	Audio.play("assets/audio/sfx/pickups/key_grab.mp3")
	Checkpoints.mark_gone(self)
	_show_window()
	_start_wave()
	model.visible = false
	for child in get_children():
		if child is OmniLight3D:
			child.visible = false


# Pauses the game and explains the shield in a window; Continue (or Enter, or Esc) closes it and the game carries on
func _show_window() -> void:
	var layer := CanvasLayer.new()
	layer.layer = 40
	layer.process_mode = Node.PROCESS_MODE_ALWAYS
	get_tree().root.add_child(layer)

	var shade := ColorRect.new()
	shade.color = Color(0.02, 0.0, 0.06, 0.65)
	shade.set_anchors_preset(Control.PRESET_FULL_RECT)
	layer.add_child(shade)

	var centre := CenterContainer.new()
	centre.set_anchors_preset(Control.PRESET_FULL_RECT)
	layer.add_child(centre)

	var panel := PanelContainer.new()
	panel.theme = WINDOW_THEME
	panel.custom_minimum_size = Vector2(760, 0)
	centre.add_child(panel)
	var margin := MarginContainer.new()
	for side in ["left", "right", "top", "bottom"]:
		margin.add_theme_constant_override("margin_" + side, 22)
	panel.add_child(margin)
	var column := VBoxContainer.new()
	column.add_theme_constant_override("separation", 12)
	margin.add_child(column)

	var title := Label.new()
	title.text = "The Shield"
	title.add_theme_font_size_override("font_size", 34)
	title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	column.add_child(title)

	# Each entry: its name, the words and key pictures that follow it in the heading, and the explanation. The keys are
	# pictures (the same ones as the controls window), taken from the input map.
	var entries := [
		{"name": "Parry", "heading": [["parry"]],
			"text": "Press it just as an enemy shot or blow is about to land. A parry throws projectiles straight back at the enemies, and each parry freezes the moment for an instant."},
		{"name": "Block", "heading": ["hold", ["parry"]],
			"text": "Keep holding after the parry window closes and the shield stays up, taking the hits for you."},
		{"name": "Throw", "heading": [["throw_shield"]],
			"text": "Hurls the shield. It bounces between up to four enemies, hitting each, then flies back to you.",
			"tail": ["Press", ["throw_shield"], "or", ["parry"], "again to call it back early."]},
		{"name": "Grapple", "heading": ["throw", ["throw_shield"], "at a green point"],
			"text": "The shield sticks to a glowing green grapple point and pulls you across to it. It also refreshes your jumps and dash, so you can chain them."},
	]
	for entry in entries:
		var row := VBoxContainer.new()
		row.add_theme_constant_override("separation", 4)
		column.add_child(row)
		var heading := HBoxContainer.new()
		heading.add_theme_constant_override("separation", 8)
		row.add_child(heading)
		heading.add_child(_window_label(entry["name"], 24, Color(0.1, 0.45, 0.5)))
		_add_words_and_keys(heading, entry["heading"], 20, Color(0.1, 0.45, 0.5))
		var body := Label.new()
		body.text = entry["text"]
		body.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		body.add_theme_font_size_override("font_size", 18)
		row.add_child(body)
		if entry.has("tail"):
			var tail := HFlowContainer.new()
			tail.add_theme_constant_override("h_separation", 6)
			row.add_child(tail)
			_add_words_and_keys(tail, entry["tail"], 18, Color.BLACK)

	var button := Button.new()
	button.text = "Continue"
	button.custom_minimum_size = Vector2(160, 40)
	button.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	button.add_theme_font_size_override("font_size", 22)
	column.add_child(button)

	var close := func() -> void:
		get_tree().paused = false
		GlobalVariables.capture_mouse()
		layer.queue_free()
		queue_free()
	button.pressed.connect(close)
	var keys := Node.new()
	keys.set_script(KEY_CATCHER)
	keys.set_meta("close", close)
	layer.add_child(keys)

	get_tree().paused = true
	Input.set_mouse_mode(Input.MOUSE_MODE_VISIBLE)
	button.grab_focus()


# Words (strings) and key pictures (an array holding the action) in a row
func _add_words_and_keys(container: Control, parts: Array, font_size: int, color: Color) -> void:
	for part in parts:
		if part is Array:
			container.add_child(ControlsHint.key_icon(part[0], KEY_PICTURE_SIZE))
		else:
			container.add_child(_window_label(part, font_size, color))


func _window_label(text: String, font_size: int, color: Color) -> Label:
	var label := Label.new()
	label.text = text
	label.add_theme_font_size_override("font_size", font_size)
	label.add_theme_color_override("font_color", color)
	label.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	return label

