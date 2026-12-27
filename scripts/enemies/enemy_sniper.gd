extends EnemyBase
class_name EnemySniper

# The sniper: slow to fire, but each shot hits like a truck, and it is a test of the parry.
#
# From long range it stops and aims a laser at the player for charge_time: a thin red line with a dot where it lands,
# following the player a little behind and growing brighter, with a rising whine. For the last lock_time the laser
# stops following and flashes: that is the moment to sidestep, dash or get behind cover. Then it fires a beam along the
# locked line for beam_damage. Walls stop the beam; other enemies don't.
#
# Parried as it fires (the shield's parry window open, facing the sniper), the beam goes straight back and kills the
# sniper. A raised shield (blocking) stops the beam but shatters. Losing sight of the player before the lock cancels the
# charge, and the sniper moves to find them again.

const ENEMY_STATES = preload("res://scripts/enemies/enemy_states.gd")
const OffhandShield = preload("res://scripts/player/offhand_shield.gd")
const LightningBolt = preload("res://scripts/weapons/lightning_bolt.gd")
const ImpactParticles = preload("res://scripts/weapons/impact_particles.gd")

@export var shoot_range := 35.0
@export var beam_damage := 80.0
@export var firing_rate := 4.0          # seconds from a shot to the next charge
@export var charge_time := 2.0          # the whole aim, the lock included
@export var lock_time := 0.35           # the last part of the charge, when the laser stops following
@export var aim_follow := 5.0           # how quickly the laser catches up with a moving player (higher: tighter)
@export var lose_sight_grace := 0.3     # out of sight this long before the lock, it gives up the charge

const AIM_HEIGHT := 1.0                 # it aims at the player's chest
const BEAM_REACH := 1.5                 # the beam goes this many times shoot_range before it gives out
const LASER_COLOR := Color(5.0, 0.3, 0.22)
const LASER_WIDTH := Vector2(0.006, 0.016)   # half-width at the start of the charge and at the lock
const LASER_PIXEL := 0.0012             # never thinner than this share of its distance from the camera (a pixel or two)
const LOCK_FLASH_RATE := 22.0           # flashes a second while locked
const DOT_SIZE := Vector2(0.1, 0.26)
const BEAM_COLOR := Color(6.0, 2.2, 1.8)
const REFLECT_COLOR := Color(5.0, 4.0, 1.2)   # parry yellow
const BEAM_WIDTH := 0.1
const BEAM_FADE := 0.22
const CHARGE_SOUND: AudioStream = preload("res://assets/audio/sfx/enemies/sniper_charge.wav")
const LOCK_SOUND := "assets/audio/sfx/enemies/bomber_beep.wav"
const FIRE_SOUND := "assets/audio/sfx/weapons/blaster.ogg"

@onready var shoot_timer: Timer = $ShootTimer
@onready var muzzle: Marker3D = $Muzzle
@onready var vision_area: Area3D = $VisionArea

var charge := -1.0                      # seconds into the current charge; below 0 when not charging
var aim_point := Vector3.ZERO
var out_of_sight := 0.0
var locked := false
var laser_mesh: ImmediateMesh
var laser_material: StandardMaterial3D
var laser: MeshInstance3D
var dot: MeshInstance3D
var charge_audio: AudioStreamPlayer3D

static var _glow_texture: GradientTexture2D
static var _across_texture: GradientTexture2D


func _ready():
	super()
	vision_area.body_entered.connect(_on_body_entered)
	vision_area.body_exited.connect(_on_body_exited)
	attack_animation_enter = "Spell_Simple_Enter"
	attack_animation_action = "Spell_Simple_Shoot"
	attack_animation_exit = "Spell_Simple_Exit"
	_build_laser()


func get_state_definitions() -> Dictionary:
	return {
		"Idle": ENEMY_STATES.IdleState.new(self),
		"Chase": ENEMY_STATES.ChaseState.new(self),
		"Attack": AimState.new(self),
		"Dead": ENEMY_STATES.DeadState.new(self),
	}


func _on_body_entered(body: Node3D):
	if body == target:
		change_state("Chase")


func _on_body_exited(body: Node3D):
	if body == target and not keeps_fighting():
		change_state("Idle")


# In range and in sight: it can take aim
func is_in_attack_range() -> bool:
	if not is_instance_valid(target):
		return false
	if global_position.distance_to(target.global_position) > shoot_range:
		return false
	return has_line_of_sight_to_player()


func can_attack() -> bool:
	return shoot_timer.is_stopped()


func has_line_of_sight_to_player() -> bool:
	if not is_instance_valid(target):
		return false
	var hit := _ray(muzzle.global_position, _target_point())
	return hit.is_empty() or hit.collider == target


func _target_point() -> Vector3:
	return target.global_position + Vector3.UP * AIM_HEIGHT


# The first wall or player along a line (other enemies don't stop it). Level bodies can share the player's layer.
func _ray(from: Vector3, to: Vector3) -> Dictionary:
	var query := PhysicsRayQueryParameters3D.create(from, to, PhysicsLayers.PLAYER | PhysicsLayers.ENVIRONMENT)
	query.exclude = [get_rid()]
	return get_world_3d().direct_space_state.intersect_ray(query)


# ---------------------------
# The charge
# ---------------------------
func start_charge() -> void:
	charge = 0.0
	out_of_sight = 0.0
	locked = false
	aim_point = _target_point()
	anim.play(attack_animation_enter)
	charge_audio.play()


func stop_charge() -> void:
	charge = -1.0
	locked = false
	laser.visible = false
	dot.visible = false
	charge_audio.stop()


func update_charge(delta: float) -> void:
	if not is_instance_valid(target):
		change_state("Idle")
		return
	if not locked:
		aim_point = aim_point.lerp(_target_point(), 1.0 - exp(-aim_follow * delta))
		if has_line_of_sight_to_player():
			out_of_sight = 0.0
		else:
			out_of_sight += delta
			if out_of_sight > lose_sight_grace:
				change_state("Chase")   # lost them: go and find them again
				return
	_face(aim_point, delta)
	charge += delta
	if not locked and charge >= charge_time - lock_time:
		locked = true
		Audio.play_at(global_position, LOCK_SOUND, 1.8)
	if charge >= charge_time:
		_fire()
		stop_charge()
		shoot_timer.start(firing_rate)
		return
	_draw_laser()


func _face(point: Vector3, delta: float) -> void:
	var flat := point - global_position
	flat.y = 0.0
	if flat.length() < 0.001:
		return
	var facing := Basis.looking_at(flat.normalized(), Vector3.UP).rotated(Vector3.UP, PI)   # the model faces +Z
	global_basis = global_basis.slerp(facing, 1.0 - exp(-rotation_speed * 2.0 * delta))


# The laser runs from the muzzle to whatever it meets first, a camera-facing strip brighter at the lock
func _draw_laser() -> void:
	var from := muzzle.global_position
	var direction := (aim_point - from).normalized()
	var hit := _ray(from, from + direction * shoot_range * BEAM_REACH)
	var end: Vector3 = hit.position if not hit.is_empty() else from + direction * shoot_range * BEAM_REACH
	var camera := get_viewport().get_camera_3d()
	var eye := camera.global_position if camera else from + Vector3.UP
	var k := clampf(charge / maxf(charge_time - lock_time, 0.01), 0.0, 1.0)
	var width := lerpf(LASER_WIDTH.x, LASER_WIDTH.y, k)
	var brightness := lerpf(0.35, 1.0, k)
	if locked:
		brightness = 1.4 if fmod(charge * LOCK_FLASH_RATE, 1.0) < 0.5 else 0.5
	laser_material.albedo_color = LASER_COLOR * brightness
	laser_mesh.clear_surfaces()
	laser_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	_ribbon(laser_mesh, from, end, width, eye)
	laser_mesh.surface_end()
	laser.visible = true
	dot.visible = not hit.is_empty() and not hit.collider.is_in_group("Player")   # on the player it would sit in front of the camera
	dot.global_position = end - direction * 0.03
	dot.scale = Vector3.ONE * lerpf(DOT_SIZE.x, DOT_SIZE.y, k) * (1.3 if locked and brightness > 1.0 else 1.0)
	(dot.material_override as StandardMaterial3D).albedo_color = LASER_COLOR * brightness


# A two-point camera-facing strip, never thinner than a pixel or two however far off its ends are
static func _ribbon(target_mesh: ImmediateMesh, from: Vector3, to: Vector3, width: float, eye: Vector3) -> void:
	var points: Array[Vector3] = [from, to]
	var widths := PackedFloat32Array([maxf(width, from.distance_to(eye) * LASER_PIXEL), maxf(width, to.distance_to(eye) * LASER_PIXEL)])
	LightningBolt.add_ribbon(target_mesh, points, widths, PackedFloat32Array([1.0, 1.0]), eye)


# ---------------------------
# The shot
# ---------------------------
func _fire() -> void:
	anim.play(attack_animation_action)
	var from := muzzle.global_position
	var direction := (aim_point - from).normalized()
	var hit := _ray(from, from + direction * shoot_range * BEAM_REACH)
	var end: Vector3 = hit.position if not hit.is_empty() else from + direction * shoot_range * BEAM_REACH
	Audio.play_at(from, FIRE_SOUND, 0.55)
	var player = hit.collider if not hit.is_empty() and hit.collider.is_in_group("Player") else null
	if player == null:
		spawn_beam(get_tree(), from, end, BEAM_COLOR)
		if not hit.is_empty():
			ImpactParticles.spawn(get_tree(), end, hit.normal, 1.5)
		return

	var shield = player.get("offhand_shield")
	var result: int = shield.take_beam(from) if shield != null and shield.has_method("take_beam") else OffhandShield.BeamResult.NONE
	match result:
		OffhandShield.BeamResult.PARRIED:
			# Straight back along its own line, into the sniper
			spawn_beam(get_tree(), from, end, BEAM_COLOR)
			spawn_beam(get_tree(), end, global_position + Vector3.UP * 1.2, REFLECT_COLOR)
			if has_method("hit_flash"):
				call("hit_flash", global_position + Vector3.UP * 1.2, 3.0, 1.9)
			Audio.play_at(global_position, FIRE_SOUND, 0.8)
			_die_from_reflection()
		OffhandShield.BeamResult.BLOCKED:
			spawn_beam(get_tree(), from, end, BEAM_COLOR)   # the shield took it and shattered
		_:
			spawn_beam(get_tree(), from, end, BEAM_COLOR)
			player.damage(beam_damage, false, self)


# Its own beam kills it outright, shield or no shield
func _die_from_reflection() -> void:
	if destroyed:
		return
	health = 0.0
	GlobalVariables.enemy_died.emit(self)
	change_state("Dead")


# A beam's flash: a bright camera-facing strip that fades out in BEAM_FADE seconds. It lives in the scene, not on the
# sniper, so it outlasts a sniper its own reflected beam has just killed.
static func spawn_beam(tree: SceneTree, from: Vector3, to: Vector3, color: Color) -> void:
	_build_textures()
	var camera := tree.root.get_camera_3d()
	var eye := camera.global_position if camera else from + Vector3.UP
	var beam_mesh := ImmediateMesh.new()
	beam_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	_ribbon(beam_mesh, from, to, BEAM_WIDTH, eye)
	beam_mesh.surface_end()
	var material := _strip_material(color)
	var beam := MeshInstance3D.new()
	beam.mesh = beam_mesh
	beam.material_override = material
	beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var parent := tree.current_scene if tree.current_scene else tree.root
	parent.add_child(beam)
	var tween := beam.create_tween()
	tween.tween_property(material, "albedo_color", Color(0, 0, 0, 1), BEAM_FADE).set_ease(Tween.EASE_IN)
	tween.tween_callback(beam.queue_free)


# ---------------------------
# Look
# ---------------------------
func _build_laser() -> void:
	_build_textures()
	laser_mesh = ImmediateMesh.new()
	laser_material = _strip_material(LASER_COLOR)
	laser = MeshInstance3D.new()
	laser.top_level = true
	laser.mesh = laser_mesh
	laser.material_override = laser_material
	laser.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	laser.extra_cull_margin = 16384.0   # rebuilt every frame; never culled
	laser.visible = false
	add_child(laser)
	laser.global_transform = Transform3D.IDENTITY

	var dot_material := FX.unshaded(LASER_COLOR, true, true)
	dot_material.albedo_texture = _glow_texture
	dot_material.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE
	dot = MeshInstance3D.new()
	dot.top_level = true
	dot.mesh = quad
	dot.material_override = dot_material
	dot.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	dot.visible = false
	add_child(dot)

	charge_audio = AudioStreamPlayer3D.new()
	charge_audio.stream = CHARGE_SOUND
	charge_audio.bus = &"SFX"
	charge_audio.unit_size = 12.0
	charge_audio.max_distance = 90.0
	charge_audio.position = muzzle.position
	add_child(charge_audio)


# Additive, bright in the middle of the strip and soft at its edges (the ribbon's UV.y runs across it)
static func _strip_material(color: Color) -> StandardMaterial3D:
	var material := FX.unshaded(color, true, true)
	material.albedo_texture = _across_texture
	material.vertex_color_use_as_albedo = true
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	return material


static func _build_textures() -> void:
	if _glow_texture != null:
		return
	_glow_texture = FX.radial_texture([0.0, 0.3, 1.0], [Color(1, 1, 1, 1), Color(1, 1, 1, 0.5), Color(1, 1, 1, 0)])
	var gradient := Gradient.new()
	gradient.offsets = PackedFloat32Array([0.0, 0.4, 0.5, 0.6, 1.0])
	gradient.colors = PackedColorArray([Color(1, 1, 1, 0), Color(1, 1, 1, 0.5), Color(1, 1, 1, 1), Color(1, 1, 1, 0.5), Color(1, 1, 1, 0)])
	_across_texture = GradientTexture2D.new()
	_across_texture.gradient = gradient
	_across_texture.fill_from = Vector2(0.0, 0.0)
	_across_texture.fill_to = Vector2(0.0, 1.0)
	_across_texture.width = 4
	_across_texture.height = 32


# ---------------------------
# The sniper's attack state: it stays put, facing the player, and charges a shot whenever it is ready; between shots
# (the shoot animation holds its last frame) it waits. Out of range or sight while waiting, it moves on.
# ---------------------------
class AimState:
	var enemy

	func _init(e):
		enemy = e

	func enter():
		enemy.velocity = Vector3.ZERO
		enemy.should_move = false

	func update(delta):
		if not is_instance_valid(enemy.target):
			enemy.change_state("Idle")
			return
		if enemy.charge >= 0.0:
			enemy.update_charge(delta)
			return
		if not enemy.is_in_attack_range():
			enemy.change_state("Chase")
			return
		enemy._face(enemy._target_point(), delta)
		if enemy.can_attack():
			enemy.start_charge()

	func exit():
		enemy.stop_charge()
		if enemy.attack_animation_exit != "" and not enemy.destroyed:
			enemy.anim.play(enemy.attack_animation_exit)
