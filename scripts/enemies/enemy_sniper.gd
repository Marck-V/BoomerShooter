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
#
# It looks unlike the other enemies: smoky dark glass and one red eye, which the laser and the beam come from. The eye
# smoulders while it waits and blazes up over the charge, so a sniper taking aim can be picked out of a crowd. After
# each shot it dashes a few metres aside (the dodgers' smear) to another spot it can see the player from.
#
# The laser and the beam have a parry-yellow core in a red glow, like every other attack that can be parried; at the
# lock the core and the eye turn fully yellow and flash: parry now.

const ENEMY_STATES = preload("res://scripts/enemies/enemy_states.gd")
const OffhandShield = preload("res://scripts/player/offhand_shield.gd")
const LightningBolt = preload("res://scripts/weapons/lightning_bolt.gd")
const ImpactParticles = preload("res://scripts/weapons/impact_particles.gd")

@export var shoot_range := 35.0
@export var beam_damage := 80.0
@export var firing_rate := 3.0          # seconds from a shot to the next charge
@export var charge_time := 2.0          # the whole aim, the lock included
@export var lock_time := 0.35           # the last part of the charge, when the laser stops following
@export var aim_follow := 5.0           # how quickly the laser catches up with a moving player (higher: tighter)
@export var lose_sight_grace := 0.3     # out of sight this long before the lock, it gives up the charge

const AIM_HEIGHT := 1.0                 # it aims at the player's chest
const BEAM_REACH := 1.5                 # the beam goes this many times shoot_range before it gives out
const LASER_COLOR := Color(5.0, 0.3, 0.22)     # the glow around the core
const CORE_COLOR := Color(5.0, 3.2, 0.5)       # parry yellow: this can be parried
const LOCK_CORE_COLOR := Color(6.0, 4.6, 0.8)  # brighter and yellower at the lock
const LASER_WIDTH := Vector2(0.006, 0.016)   # half-width of the core at the start of the charge and at the lock
const GLOW_WIDTH := 2.6                       # the red glow is this many times as wide as the core
const LASER_PIXEL := 0.0012             # never thinner than this share of its distance from the camera (a pixel or two)
const LOCK_FLASH_RATE := 22.0           # flashes a second while locked
const DOT_SIZE := Vector2(0.1, 0.26)
const BEAM_COLOR := Color(6.0, 0.6, 0.3)      # the beam's red glow; its core is CORE_COLOR
const REFLECT_COLOR := Color(5.0, 4.0, 1.2)   # parry yellow, all of it
const BEAM_WIDTH := 0.1
const BEAM_FADE := 0.22
const CHARGE_SOUND: AudioStream = preload("res://assets/audio/sfx/enemies/sniper_charge.wav")
const LOCK_SOUND := "assets/audio/sfx/enemies/bomber_beep.wav"
const FIRE_SOUND := "assets/audio/sfx/weapons/blaster.ogg"
const GLASS: ShaderMaterial = preload("res://shaders/enemies/glass_shader.tres")   # the body: smoky dark glass
const BODY_COLOR := Color(0.3, 0.3, 0.35)    # the glass's albedo
const JOINT_COLOR := Color(0.1, 0.1, 0.12)
const EYE_COLOR := Color(6.0, 0.3, 0.2)
const EYE_RADIUS := 0.06
const EYE_OFFSET := Vector3(0.0, 0.12, 0.13)  # on the head bone: the middle of the face
const EYE_GLOW_SIZE := Vector2(0.12, 0.3)   # the glow around the eye at rest and at the lock
const EYE_GLOW_ENERGY := Vector2(0.1, 0.35)   # multiplies EYE_COLOR
const DASH_DISTANCE := Vector2(3.5, 6.0)      # how far it dashes aside after a shot
const DASH_SPEED := 16.0                      # m/s: a dash takes about a third of a second
const DASH_PAUSE := 0.25                      # after the shot it holds still this long, then dashes
const DASH_KEEP_AWAY := 8.0                   # it doesn't dash closer to the player than this

# Read by DodgeSmear to size the streak
var dodge_speed := DASH_SPEED
var dodge_duration := 0.3

@onready var shoot_timer: Timer = $ShootTimer
@onready var muzzle: Marker3D = $Muzzle
@onready var vision_area: Area3D = $VisionArea

var charge := -1.0                      # seconds into the current charge; below 0 when not charging
var aim_point := Vector3.ZERO
var out_of_sight := 0.0
var locked := false
var laser_mesh: ImmediateMesh
var laser_material: StandardMaterial3D
var core_material: StandardMaterial3D
var laser: MeshInstance3D
var dot: MeshInstance3D
var charge_audio: AudioStreamPlayer3D
var eye: MeshInstance3D
var eye_glow: MeshInstance3D
var eye_glow_material: StandardMaterial3D
var dash_to := Vector3.INF              # where it will dash after the shot; INF when it won't
var dash_velocity := Vector3.ZERO
var dash_left := 0.0                     # seconds of dash still to go; above 0 while dashing
var since_shot := INF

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
	_dress()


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
	var hit := _ray(_shot_origin(), _target_point())
	return hit.is_empty() or hit.collider == target


# The laser and the beam come out of the eye
func _shot_origin() -> Vector3:
	return eye.global_position if is_instance_valid(eye) else muzzle.global_position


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
	_set_eye_glow(0.0, false)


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
		since_shot = 0.0
		_plan_dash()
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
	var from := _shot_origin()
	var direction := (aim_point - from).normalized()
	var hit := _ray(from, from + direction * shoot_range * BEAM_REACH)
	var end: Vector3 = hit.position if not hit.is_empty() else from + direction * shoot_range * BEAM_REACH
	var camera := get_viewport().get_camera_3d()
	var eye := camera.global_position if camera else from + Vector3.UP
	var k := clampf(charge / maxf(charge_time - lock_time, 0.01), 0.0, 1.0)
	var width := lerpf(LASER_WIDTH.x, LASER_WIDTH.y, k)
	var brightness := lerpf(0.35, 1.0, k)
	var flash := locked and fmod(charge * LOCK_FLASH_RATE, 1.0) < 0.5
	if locked:
		brightness = 1.4 if flash else 0.6
	laser_material.albedo_color = LASER_COLOR * brightness * (0.6 if locked else 1.0)
	core_material.albedo_color = (LOCK_CORE_COLOR if locked else CORE_COLOR) * brightness
	_set_eye_glow(k, flash)
	laser_mesh.clear_surfaces()
	laser_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES, laser_material)
	_ribbon(laser_mesh, from, end, width * GLOW_WIDTH, eye)
	laser_mesh.surface_end()
	laser_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES, core_material)
	_ribbon(laser_mesh, from, end, width, eye)
	laser_mesh.surface_end()
	laser.visible = true
	dot.visible = not hit.is_empty() and not hit.collider.is_in_group("Player")   # on the player it would sit in front of the camera
	dot.global_position = end - direction * 0.03
	dot.scale = Vector3.ONE * lerpf(DOT_SIZE.x, DOT_SIZE.y, k) * (1.3 if flash else 1.0)
	(dot.material_override as StandardMaterial3D).albedo_color = core_material.albedo_color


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
	var from := _shot_origin()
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
			spawn_beam(get_tree(), end, global_position + Vector3.UP * 1.2, REFLECT_COLOR, LOCK_CORE_COLOR)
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
# `color` is the glow; `core` the narrower bright middle.
static func spawn_beam(tree: SceneTree, from: Vector3, to: Vector3, color: Color, core: Color = CORE_COLOR) -> void:
	_build_textures()
	var camera := tree.root.get_camera_3d()
	var eye := camera.global_position if camera else from + Vector3.UP
	var glow_material := _strip_material(color)
	var core_strip := _strip_material(core * 1.3)
	var beam_mesh := ImmediateMesh.new()
	beam_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES, glow_material)
	_ribbon(beam_mesh, from, to, BEAM_WIDTH, eye)
	beam_mesh.surface_end()
	beam_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES, core_strip)
	_ribbon(beam_mesh, from, to, BEAM_WIDTH * 0.4, eye)
	beam_mesh.surface_end()
	var beam := MeshInstance3D.new()
	beam.mesh = beam_mesh
	beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var parent := tree.current_scene if tree.current_scene else tree.root
	parent.add_child(beam)
	var tween := beam.create_tween().set_parallel()
	tween.tween_property(glow_material, "albedo_color", Color(0, 0, 0, 1), BEAM_FADE).set_ease(Tween.EASE_IN)
	tween.tween_property(core_strip, "albedo_color", Color(0, 0, 0, 1), BEAM_FADE).set_ease(Tween.EASE_IN)
	tween.chain().tween_callback(beam.queue_free)


# ---------------------------
# Dashing aside after a shot
# ---------------------------
# A spot to the side of the line to the player, DASH_DISTANCE away, that it can dash to in a straight line on the
# navigation mesh, that isn't closer to the player than DASH_KEEP_AWAY or out of range, and that it can see the
# player from. None found (a narrow ledge, a corner): it stays put.
func _plan_dash() -> void:
	dash_to = Vector3.INF
	if not is_instance_valid(target):
		return
	var map := get_world_3d().navigation_map
	var here := navmesh_point_here()
	var to_player := target.global_position - global_position
	to_player.y = 0.0
	var side := to_player.cross(Vector3.UP).normalized()
	var eye_height := _shot_origin().y - global_position.y
	var first_side := 1.0 if randf() < 0.5 else -1.0
	for attempt in 10:
		var way := side * (first_side if attempt % 2 == 0 else -first_side)
		way = way.rotated(Vector3.UP, randf_range(-0.5, 0.5))
		var spot := NavigationServer3D.map_get_closest_point(map, here + way * randf_range(DASH_DISTANCE.x, DASH_DISTANCE.y))
		var straight := Vector2(spot.x - here.x, spot.z - here.z).length()
		if straight < DASH_DISTANCE.x * 0.7 or absf(spot.y - here.y) > 0.6:
			continue
		var from_player := spot.distance_to(target.global_position)
		if from_player < DASH_KEEP_AWAY or from_player > shoot_range * 0.9:
			continue
		# Straight there: the path is no longer than the straight line, so nothing is in the way
		var path := NavigationServer3D.map_get_path(map, here, spot, true)
		if path.is_empty() or path[path.size() - 1].distance_to(spot) > 0.3:
			continue
		var length := 0.0
		for n in range(1, path.size()):
			length += path[n - 1].distance_to(path[n])
		if length > straight * 1.1:
			continue
		var hit := _ray(spot + Vector3.UP * eye_height, _target_point())
		if not hit.is_empty() and hit.collider != target:
			continue
		dash_to = spot
		return


func will_dash() -> bool:
	return dash_to != Vector3.INF


func is_dash_running() -> bool:
	return dash_left > 0.0


func start_dash() -> void:
	var flat := dash_to - navmesh_point_here()
	flat.y = 0.0
	dash_to = Vector3.INF
	dash_left = flat.length() / DASH_SPEED
	dodge_duration = dash_left
	dash_velocity = flat.normalized() * DASH_SPEED
	DodgeSmear.vanish(self, dash_velocity)


func update_dash(delta: float) -> void:
	dash_left -= delta
	velocity = dash_velocity
	move_and_slide()
	if dash_left <= 0.0:
		end_dash()


func end_dash() -> void:
	dash_left = 0.0
	velocity = Vector3.ZERO
	if is_dodging:
		is_dodging = false
		set_dodge_vanished(false)
		dodge_ended()


func _physics_process(delta):
	super(delta)
	since_shot += delta


# ---------------------------
# Look
# ---------------------------
# Smoky dark glass, dark joints and a red eye on the head
func _dress() -> void:
	if model:
		var glass := GLASS.duplicate() as ShaderMaterial
		glass.set_shader_parameter("albedo", BODY_COLOR)
		model.set_surface_override_material(0, glass)
		if model.mesh.get_surface_count() > 1:
			var joints := StandardMaterial3D.new()
			joints.albedo_color = JOINT_COLOR
			joints.roughness = 0.5
			joints.cull_mode = BaseMaterial3D.CULL_DISABLED
			model.set_surface_override_material(1, joints)
		cache_original_materials()   # a shield, once it breaks, gives back these, not the grunts' purple

	var head := find_child("Head", true, false) as Node3D
	if head == null:
		return
	var sphere := SphereMesh.new()
	sphere.radius = EYE_RADIUS
	sphere.height = EYE_RADIUS * 2.0
	sphere.radial_segments = 12
	sphere.rings = 6
	eye = MeshInstance3D.new()
	eye.mesh = sphere
	eye.material_override = FX.unshaded(EYE_COLOR)
	eye.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	head.add_child(eye)
	eye.position = EYE_OFFSET

	var quad := QuadMesh.new()
	quad.size = Vector2.ONE
	eye_glow_material = FX.unshaded(EYE_COLOR, true, true)
	eye_glow_material.albedo_texture = _glow_texture
	eye_glow_material.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	eye_glow = MeshInstance3D.new()
	eye_glow.mesh = quad
	eye_glow.material_override = eye_glow_material
	eye_glow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	eye.add_child(eye_glow)
	eye_glow.position = Vector3(0.0, 0.0, 0.03)   # a little in front, so the head doesn't cut into it
	_set_eye_glow(0.0, false)


# k: 0 at rest, 1 at the lock. Flashing with the laser once locked.
func _set_eye_glow(k: float, flash: bool) -> void:
	if eye_glow == null:
		return
	var size := lerpf(EYE_GLOW_SIZE.x, EYE_GLOW_SIZE.y, k * k) * (1.25 if flash else 1.0)
	eye_glow.scale = Vector3.ONE * size
	var colour := LOCK_CORE_COLOR if flash else EYE_COLOR   # yellow flashes at the lock: parry now
	eye_glow_material.albedo_color = colour * lerpf(EYE_GLOW_ENERGY.x, EYE_GLOW_ENERGY.y, k)
	(eye.material_override as StandardMaterial3D).albedo_color = colour * lerpf(0.3, 1.0, k)   # dim at rest, so only aiming eyes bloom


func _build_laser() -> void:
	_build_textures()
	laser_mesh = ImmediateMesh.new()
	laser_material = _strip_material(LASER_COLOR)
	core_material = _strip_material(CORE_COLOR)
	laser = MeshInstance3D.new()
	laser.top_level = true
	laser.mesh = laser_mesh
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
# The sniper's attack state: it stays put, facing the player, and charges a shot whenever it is ready. After a shot it
# dashes aside, then waits for the next. Out of range or sight while waiting, it moves on.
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
		if enemy.is_dash_running():
			enemy.update_dash(delta)
			return
		if enemy.will_dash():
			if enemy.since_shot >= enemy.DASH_PAUSE:
				enemy.start_dash()
			return
		if not enemy.is_in_attack_range():
			enemy.change_state("Chase")
			return
		enemy._face(enemy._target_point(), delta)
		if enemy.can_attack():
			enemy.start_charge()

	func exit():
		enemy.stop_charge()
		enemy.end_dash()
		enemy.dash_to = Vector3.INF
		if enemy.attack_animation_exit != "" and not enemy.destroyed:
			enemy.anim.play(enemy.attack_animation_exit)
