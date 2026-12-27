extends Node3D

# The Archive's scenery beyond the level (level 3): colossal stacks of shelves in every direction, rising out of a pit
# far below and up past the light into the dark, with a few labels glowing on them; far-off lamps hanging between them,
# some flickering; and dust drifting through the lamplight around the player. Built in code, like the synthwave
# backdrop. The stacks stay put in the world (they are the place, not a skybox): rows on a grid around the level,
# kept clear of it, fading into the fog with distance.

const FlameParticles = preload("res://scripts/weapons/flame_particles.gd")
const SHELF: StandardMaterial3D = preload("res://trenchbroom/textures/archive/shelf.tres")

@export var random_seed := 3
@export var row_spacing := 30.0          # between the rows of stacks (they run along x)
@export var keep_clear := 14.0           # around the level's own bounds
@export var reach := 380.0               # how far out the stacks go
@export var pit_depth := -140.0          # where the stacks start, far below the floor
@export var dust := true
@export var far_lamps := true

const STEP_FPS := 12.0                   # flicker in stepped, low-framerate time like the rest of the game
const DUST_BOX := Vector3(18.0, 7.0, 18.0)

var rng := RandomNumberGenerator.new()
var lamps: Array[MeshInstance3D] = []
var lamp_flicker: Array[float] = []      # 0 = steady; otherwise how often it stutters
var dust_particles: GPUParticles3D


func _ready() -> void:
	top_level = true
	global_transform = Transform3D.IDENTITY
	rng.seed = random_seed
	if dust:
		_build_dust()
	# The level builds its map when it starts: measure it once it is there
	var level := get_tree().current_scene
	if level is LevelBase and not level.is_built:
		await level.built
	var bounds := _level_bounds()
	_build_stacks(bounds)
	if far_lamps:
		_build_lamps(bounds)


func _process(_delta: float) -> void:
	var camera := get_viewport().get_camera_3d()
	if camera and dust_particles:
		dust_particles.global_position = camera.global_position
	var time := floorf(Time.get_ticks_msec() / 1000.0 * STEP_FPS) / STEP_FPS
	for i in lamps.size():
		if lamp_flicker[i] > 0.0:
			var on := sin(time * lamp_flicker[i] + i * 1.7) > -0.6 or fmod(time * 7.0 + i, 1.0) < 0.5
			lamps[i].visible = on


# Rows of stacks along x, broken into segments by cross aisles, with the level's own footprint left empty
func _build_stacks(bounds: AABB) -> void:
	var clear := bounds.grow(keep_clear)
	var center := bounds.get_center()
	var transforms: Array[Transform3D] = []
	var z := center.z - reach
	while z < center.z + reach:
		var depth := rng.randf_range(5.0, 9.0)
		var x := center.x - reach + rng.randf_range(0.0, 20.0)
		while x < center.x + reach:
			var length := rng.randf_range(28.0, 80.0)
			var top := rng.randf_range(50.0, 260.0)
			var box := AABB(Vector3(x, pit_depth, z - depth * 0.5), Vector3(length, top - pit_depth, depth))
			var mid := box.get_center()
			var overlaps := box.position.x < clear.end.x and box.end.x > clear.position.x \
					and box.position.z < clear.end.z and box.end.z > clear.position.z
			if not overlaps and Vector2(mid.x - center.x, mid.z - center.z).length() < reach:
				transforms.append(Transform3D(Basis.from_scale(box.size), mid))
			x += length + rng.randf_range(7.0, 14.0)
		z += row_spacing

	# The shelf texture laid on in world space, so every stack shows it at its real size (one tile = 4 m)
	var material := SHELF.duplicate() as StandardMaterial3D
	material.uv1_triplanar = true
	material.uv1_world_triplanar = true
	material.uv1_scale = Vector3.ONE * 0.25
	var mesh := BoxMesh.new()
	mesh.material = material
	var multimesh := MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	multimesh.mesh = mesh
	multimesh.instance_count = transforms.size()
	for i in transforms.size():
		multimesh.set_instance_transform(i, transforms[i])
	var stacks := MultiMeshInstance3D.new()
	stacks.name = "Stacks"
	stacks.multimesh = multimesh
	stacks.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(stacks)


# Lamps hanging in the aisles between the stacks out in the dark: soft amber glows, a few of them stuttering
func _build_lamps(bounds: AABB) -> void:
	var clear := bounds.grow(keep_clear)
	var center := bounds.get_center()
	var glow := FX.radial_texture([0.0, 0.25, 1.0], [Color(1.0, 0.85, 0.55, 1.0), Color(1.0, 0.55, 0.15, 0.5), Color(1.0, 0.4, 0.1, 0.0)])
	var material := FX.unshaded(Color(2.2, 1.5, 0.8), true, true)
	material.albedo_texture = glow
	material.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	material.disable_fog = false
	var quad := QuadMesh.new()
	quad.material = material
	var placed := 0
	while placed < 90:
		var p := Vector3(center.x + rng.randf_range(-reach, reach) * 0.6, rng.randf_range(4.0, 70.0),
				center.z + rng.randf_range(-reach, reach) * 0.6)
		if clear.has_point(Vector3(p.x, clear.get_center().y, p.z)):
			continue
		var lamp := MeshInstance3D.new()
		lamp.mesh = quad
		lamp.scale = Vector3.ONE * rng.randf_range(2.5, 5.0)
		lamp.position = p
		lamp.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(lamp)
		lamps.append(lamp)
		lamp_flicker.append(rng.randf_range(2.0, 9.0) if rng.randf() < 0.25 else 0.0)
		placed += 1


# Dust hanging in the air around the player, catching the light as it drifts down
func _build_dust() -> void:
	dust_particles = FlameParticles.make_emitter({
		"amount": 140, "lifetime": 9.0, "texture": null, "additive": true,
		"size": 0.05, "speed": Vector2(0.05, 0.25), "damping": Vector2(0.0, 0.0),
		"spread": 180.0, "gravity": Vector3(0, -0.04, 0),
		"direction": Vector3.DOWN, "box": DUST_BOX,
		"scale_curve": [Vector2(0.0, 0.0), Vector2(0.15, 1.0), Vector2(0.85, 1.0), Vector2(1.0, 0.0)],
		"colors": [[0.0, Color(1.0, 0.78, 0.45, 0.55)], [0.5, Color(1.0, 0.65, 0.3, 0.4)]],
	})
	dust_particles.top_level = true
	dust_particles.visibility_aabb = AABB(-DUST_BOX - Vector3(8, 8, 8), (DUST_BOX + Vector3(8, 8, 8)) * 2.0)
	dust_particles.preprocess = 9.0
	dust_particles.emitting = true
	add_child(dust_particles)


# The level's extent from its map geometry (not from this node's own meshes)
func _level_bounds() -> AABB:
	var box := AABB()
	var first := true
	var scene := get_tree().current_scene
	if scene == null:
		return AABB(Vector3(-20, -2, -20), Vector3(40, 20, 40))
	for node in scene.find_children("*", "MeshInstance3D", true, false):
		var mesh_instance := node as MeshInstance3D
		if mesh_instance.mesh == null or is_ancestor_of(mesh_instance) or not node.get_parent() is StaticBody3D:
			continue
		var world := mesh_instance.global_transform * mesh_instance.get_aabb()
		box = world if first else box.merge(world)
		first = false
	return box if not first else AABB(Vector3(-20, -2, -20), Vector3(40, 20, 40))
