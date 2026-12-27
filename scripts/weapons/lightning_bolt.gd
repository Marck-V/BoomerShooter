extends Node3D

# Lightning, shared by everything electric: the lightning gun's shot and chain, the crackle on enemies it hits, and the
# arcs on the gun model.
#
# Shapes are fractal (bent at every scale, each smaller bend gentler than the one above it) with side branches that
# thin out and fade. They are drawn as camera-facing ribbons with shaders/player/lightning_bolt.gdshader: a white core in a
# blue-to-violet glow.
#
# A strike (LightningBolt.strike()) lives about a quarter of a second: it re-strikes a few times in a fresh shape,
# flickering as it dies, flashes a light where it lands and throws sparks there.
#
# The static functions (fractal, roughen, add_ribbon, new_material, add_arc, strobe) are for code that draws its own
# arcs, like the electric aura, the gun's model and the lightning ammo vial. add_arc and strobe draw and flicker a small
# arc the same way a strike does, so all the lightning in the game looks alike.

const SHADER: Shader = preload("res://shaders/player/lightning_bolt.gdshader")

const DEFAULTS := {
	"width": 0.12,            # half-width of the glow in metres; the white core is a fraction of it
	"start_width": -1.0,      # if set, the bolt starts this thin and swells to `width` over `start_ramp` metres
	"start_ramp": 4.0,
	"branches": -1,           # side branches; -1 picks a number from the bolt's length
	"detail": 0.05,           # how far the biggest bend strays, as a share of the bolt's length...
	"max_bend": 0.45,         # ...but never more than this many metres, so long bolts stay on course
	"time": 0.26,             # seconds the strike lasts
	"restrikes": 3,           # fresh shapes over its life
	"light": true,            # a flash of light where it lands (and halfway along a long bolt)
	"sparks": true,           # a burst of sparks where it lands
	"energy": 5.0,
	"follow": null,           # a Node3D (the gun's muzzle) the bolt's start stays on while it lives; the end stays put
	"inner_color": null,      # Colors to recolor the glow (the shader's blue and violet by default): the chain carrying
	"outer_color": null,      # fire with the Conduit upgrade burns orange
}
const LIGHT_COLOR := Color(0.45, 0.55, 1.0)
const LIGHT_ENERGY := 5.0
const LIGHT_RANGE := 5.0
# Where a bolt lands: streaks of white-hot sparks cooling to blue and violet as they arc away, a few round embers that
# drift and fade a moment longer, and a brief round flash
const SPARK_COUNT := 18
const SPARK_TIME := 0.4                  # a streak's life
const SPARK_TRAIL := 0.07                # seconds of path each streak shows: its length
const EMBER_COUNT := 7
const EMBER_TIME := 0.6
const FLASH_TIME := 0.12
const FLASH_SIZE := 0.7
const SPARK_LIFETIME := EMBER_TIME       # the longest of them: the bolt waits for it before it goes

static var _spark_mesh: TubeTrailMesh
static var _ember_mesh: QuadMesh
static var _flash_mesh: QuadMesh

var start := Vector3.ZERO
var end := Vector3.ZERO
var settings := {}
var mesh: ImmediateMesh
var material: ShaderMaterial
var lights: Array[OmniLight3D] = []
var age := 0.0
var strike_index := -1
# The current shape, kept so it can be redrawn when the start moves: each path is
# {points, widths, alphas, along} where `along` is how far each point is from start (0) to end (1)
var _paths: Array[Dictionary] = []
var _built_start := Vector3.ZERO


# Fires a bolt from start to end (world positions). `options` overrides any of DEFAULTS. Returns the bolt's node.
static func strike(tree: SceneTree, from: Vector3, to: Vector3, options := {}) -> Node3D:
	var bolt = new()
	bolt.start = from
	bolt.end = to
	bolt.settings = DEFAULTS.duplicate()
	bolt.settings.merge(options, true)
	var parent := tree.current_scene if tree.current_scene else tree.root
	parent.add_child(bolt)
	return bolt


func _ready() -> void:
	top_level = true
	global_transform = Transform3D.IDENTITY
	mesh = ImmediateMesh.new()
	material = new_material(settings["energy"])
	if settings["inner_color"] != null:
		material.set_shader_parameter("inner_color", settings["inner_color"])
	if settings["outer_color"] != null:
		material.set_shader_parameter("outer_color", settings["outer_color"])
	var instance := MeshInstance3D.new()
	instance.mesh = mesh
	instance.material_override = material
	instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	instance.extra_cull_margin = 16384.0   # the mesh is rebuilt every strike; never let it be culled
	add_child(instance)

	if settings["light"]:
		lights.append(_make_light(end))
		if start.distance_to(end) > 8.0:
			lights.append(_make_light(start.lerp(end, 0.55)))
	if settings["sparks"]:
		_spawn_sparks()


func _process(delta: float) -> void:
	age += delta
	var life: float = settings["time"]
	if age >= maxf(life, SPARK_LIFETIME + 0.05):
		queue_free()
		return
	if age >= life:
		mesh.clear_surfaces()
		for light in lights:
			light.light_energy = 0.0
		return

	# A fresh shape at every restrike; each one starts bright and fades fast, with the odd dark frame: a strobe
	var follow = settings["follow"]   # untyped: it may have been freed (weapon swap, death)
	if follow != null and is_instance_valid(follow):
		start = (follow as Node3D).global_position
	var restrikes: int = settings["restrikes"]
	var slot := life / restrikes
	var index := mini(int(age / slot), restrikes - 1)
	if index != strike_index:
		strike_index = index
		_build()
	elif follow != null:
		_draw()   # same shape, pulled along to where the muzzle is now
	var into_slot := (age - slot * index) / slot
	var peak := 1.0 - 0.25 * index
	var level := peak * strobe(into_slot)
	material.set_shader_parameter("intensity", level)
	for light in lights:
		light.light_energy = LIGHT_ENERGY * level


func _build() -> void:
	var width: float = settings["width"]
	var length := start.distance_to(end)

	var detail := minf(settings["detail"], settings["max_bend"] / maxf(length, 0.01))
	var main := fractal(start, end, detail, maxf(length / 32.0, 0.08))
	var widths := PackedFloat32Array()
	var alphas := PackedFloat32Array()
	var start_width: float = settings["start_width"]
	for i in main.size():
		var t := float(i) / (main.size() - 1)
		var w := width * lerpf(1.0, 0.75, t)                              # a little thinner where it lands
		if start_width >= 0.0:
			w = lerpf(start_width, w, clampf(main[i].distance_to(start) / settings["start_ramp"], 0.0, 1.0))
		widths.append(w)
		alphas.append(1.0)

	_built_start = start
	_paths.clear()
	_add_path(main, widths, alphas)

	var branch_count: int = settings["branches"]
	if branch_count < 0:
		branch_count = clampi(int(length / 5.0), 0, 3)
	var direction := (end - start).normalized()
	for b in branch_count:
		var at := randi_range(int(main.size() * 0.3), int(main.size() * 0.85))   # not right at the gun
		var origin := main[at]
		var axis := direction.cross(Vector3(randf_range(-1, 1), randf_range(-1, 1), randf_range(-1, 1))).normalized()
		if axis.length_squared() < 0.5:
			continue
		var heading := direction.rotated(axis, deg_to_rad(randf_range(15.0, 35.0)))
		var reach := minf(length * randf_range(0.06, 0.16), 2.0)
		var branch := fractal(origin, origin + heading * reach, 0.12, maxf(reach / 12.0, 0.05))
		var branch_widths := PackedFloat32Array()
		var branch_alphas := PackedFloat32Array()
		for i in branch.size():
			var t := float(i) / (branch.size() - 1)
			branch_widths.append(widths[at] * lerpf(0.55, 0.15, t))
			branch_alphas.append(lerpf(0.8, 0.0, t))
		_add_path(branch, branch_widths, branch_alphas)
	_draw()


func _add_path(points: Array[Vector3], widths: PackedFloat32Array, alphas: PackedFloat32Array) -> void:
	var line := end - start
	var length_squared := maxf(line.length_squared(), 0.0001)
	var along := PackedFloat32Array()
	for point in points:
		along.append(clampf((point - start).dot(line) / length_squared, 0.0, 1.0))
	_paths.append({"points": points, "widths": widths, "alphas": alphas, "along": along})


# Draws the current shape. If the start has moved since it was built (it follows the muzzle), every point shifts by
# that much, fading to nothing at the far end, so the bolt stays on the barrel while the end stays where it landed.
func _draw() -> void:
	var camera := get_viewport().get_camera_3d()
	var eye := camera.global_position if camera else start + Vector3.UP * 5.0
	var moved := start - _built_start
	mesh.clear_surfaces()
	mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	for path in _paths:
		var points: Array[Vector3] = path["points"]
		var along: PackedFloat32Array = path["along"]
		var shifted: Array[Vector3] = []
		for i in points.size():
			shifted.append(points[i] + moved * (1.0 - along[i]))
		add_ribbon(mesh, shifted, path["widths"], path["alphas"], eye)
	mesh.surface_end()


func _make_light(at: Vector3) -> OmniLight3D:
	var light := OmniLight3D.new()
	light.light_color = LIGHT_COLOR
	light.light_energy = LIGHT_ENERGY
	light.omni_range = LIGHT_RANGE
	light.shadow_enabled = false
	add_child(light)
	light.global_position = at
	return light


func _spawn_sparks() -> void:
	if _spark_mesh == null:
		_build_spark_meshes()
	var away := (start - end).normalized()   # back towards where the bolt came from, off the surface it hit

	# Streaks: each spark's trail is drawn as a thin round tube, thick and hot at the head, tapering to nothing behind
	var streak_fade := Gradient.new()
	streak_fade.offsets = PackedFloat32Array([0.0, 0.35, 1.0])
	streak_fade.colors = PackedColorArray([Color(1, 1, 1, 1), Color(0.6, 0.8, 1.0, 0.9), Color(0.5, 0.3, 1.0, 0.0)])
	var streak_ramp := GradientTexture1D.new()
	streak_ramp.gradient = streak_fade
	var streak_process := ParticleProcessMaterial.new()
	streak_process.direction = away
	streak_process.spread = 75.0
	streak_process.initial_velocity_min = 3.0
	streak_process.initial_velocity_max = 8.0
	streak_process.gravity = Vector3(0.0, -12.0, 0.0)
	streak_process.damping_min = 1.0
	streak_process.damping_max = 3.0
	streak_process.scale_min = 0.6
	streak_process.scale_max = 1.2
	streak_process.lifetime_randomness = 0.5
	streak_process.color_ramp = streak_ramp
	var streaks := GPUParticles3D.new()
	streaks.one_shot = true
	streaks.explosiveness = 1.0
	streaks.amount = SPARK_COUNT
	streaks.lifetime = SPARK_TIME
	streaks.fixed_fps = 60                # smooth trails
	streaks.trail_enabled = true
	streaks.trail_lifetime = SPARK_TRAIL
	streaks.process_material = streak_process
	streaks.draw_pass_1 = _spark_mesh
	streaks.visibility_aabb = AABB(Vector3(-3, -3, -3), Vector3(6, 6, 6))
	add_child(streaks)
	streaks.global_position = end
	streaks.emitting = true

	# Embers: soft round glows, slower, shrinking as they cool
	var ember_fade := Gradient.new()
	ember_fade.offsets = PackedFloat32Array([0.0, 0.4, 1.0])
	ember_fade.colors = PackedColorArray([Color(1, 1, 1, 1), Color(0.55, 0.75, 1.0, 0.8), Color(0.5, 0.3, 1.0, 0.0)])
	var ember_ramp := GradientTexture1D.new()
	ember_ramp.gradient = ember_fade
	var shrink := Curve.new()
	shrink.add_point(Vector2(0.0, 1.0))
	shrink.add_point(Vector2(1.0, 0.1))
	var shrink_texture := CurveTexture.new()
	shrink_texture.curve = shrink
	var ember_process := ParticleProcessMaterial.new()
	ember_process.direction = away
	ember_process.spread = 90.0
	ember_process.initial_velocity_min = 1.0
	ember_process.initial_velocity_max = 3.5
	ember_process.gravity = Vector3(0.0, -4.0, 0.0)
	ember_process.damping_min = 2.0
	ember_process.damping_max = 4.0
	ember_process.scale_min = 0.3
	ember_process.scale_max = 1.0
	ember_process.scale_curve = shrink_texture
	ember_process.lifetime_randomness = 0.5
	ember_process.color_ramp = ember_ramp
	var embers := GPUParticles3D.new()
	embers.one_shot = true
	embers.explosiveness = 0.8
	embers.amount = EMBER_COUNT
	embers.lifetime = EMBER_TIME
	embers.process_material = ember_process
	embers.draw_pass_1 = _ember_mesh
	embers.visibility_aabb = AABB(Vector3(-2, -2, -2), Vector3(4, 4, 4))
	add_child(embers)
	embers.global_position = end
	embers.emitting = true

	# The flash: a round glow on the spot, gone in a blink
	var flash := MeshInstance3D.new()
	flash.mesh = _flash_mesh
	flash.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var flash_material := (_flash_mesh.material as StandardMaterial3D).duplicate() as StandardMaterial3D
	flash.material_override = flash_material
	add_child(flash)
	flash.global_position = end + away * 0.05
	var tween := create_tween()
	tween.tween_property(flash_material, "albedo_color:a", 0.0, FLASH_TIME).set_ease(Tween.EASE_OUT)
	tween.parallel().tween_property(flash, "scale", Vector3.ONE * 1.5, FLASH_TIME)
	tween.tween_callback(flash.queue_free)


# Built once and shared by every bolt
static func _build_spark_meshes() -> void:
	var glow := FX.radial_texture([0.0, 0.25, 1.0], [Color(1, 1, 1, 1), Color(1, 1, 1, 0.55), Color(1, 1, 1, 0)])

	var streak_material := FX.unshaded(Color(2.5, 3.0, 4.0), true, true)
	streak_material.vertex_color_use_as_albedo = true
	streak_material.use_particle_trails = true
	var taper := Curve.new()
	taper.add_point(Vector2(0.0, 1.0))
	taper.add_point(Vector2(1.0, 0.0))
	_spark_mesh = TubeTrailMesh.new()
	_spark_mesh.radius = 0.009
	_spark_mesh.radial_steps = 6
	_spark_mesh.sections = 5
	_spark_mesh.section_length = 0.08
	_spark_mesh.section_rings = 2
	_spark_mesh.curve = taper
	_spark_mesh.material = streak_material

	var ember_material := FX.unshaded(Color(2.2, 2.7, 3.6), true, true)
	ember_material.vertex_color_use_as_albedo = true
	ember_material.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	ember_material.albedo_texture = glow
	_ember_mesh = QuadMesh.new()
	_ember_mesh.size = Vector2(0.045, 0.045)
	_ember_mesh.material = ember_material

	var flash_material := FX.unshaded(Color(1.6, 1.9, 2.6, 1.0), true, true)
	flash_material.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	flash_material.albedo_texture = glow
	_flash_mesh = QuadMesh.new()
	_flash_mesh.size = Vector2(FLASH_SIZE, FLASH_SIZE)
	_flash_mesh.material = flash_material


# ---------------------------------------------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------------------------------------------

# A ShaderMaterial for drawing bolts. Each user gets its own so it can strobe it.
static func new_material(energy := 5.0) -> ShaderMaterial:
	var mat := ShaderMaterial.new()
	mat.shader = SHADER
	mat.set_shader_parameter("energy", energy)
	return mat


# A jagged path from a to b by midpoint displacement: every segment is split at a point pushed off sideways, the push
# shrinking at each finer level, until segments are shorter than min_segment. detail is the first push as a share of
# the length (so a straight-ish bolt wants something like 0.05; a short twitchy arc 0.2). max_offset, if given, keeps every point within that distance of the straight line (for arcs that must
# stay inside something).
static func fractal(a: Vector3, b: Vector3, detail := 0.11, min_segment := 0.1, max_offset := INF) -> Array[Vector3]:
	var span := b - a
	var length := span.length()
	var points: Array[Vector3] = [a, b]
	if length < 0.0001:
		return points
	var direction := span / length
	var side := direction.cross(Vector3.UP)
	if side.length_squared() < 0.01:
		side = direction.cross(Vector3.RIGHT)
	side = side.normalized()
	var up := direction.cross(side).normalized()

	var push := length * detail
	var segment := length
	for depth in 8:
		if segment < min_segment:
			break
		var refined: Array[Vector3] = []
		for i in points.size() - 1:
			var mid := (points[i] + points[i + 1]) * 0.5
			mid += side * randf_range(-push, push) + up * randf_range(-push, push)
			refined.append(points[i])
			refined.append(mid)
		refined.append(points[-1])
		points = refined
		push *= 0.55
		segment *= 0.5

	if max_offset < INF:
		for i in points.size():
			var along := (points[i] - a).dot(direction)
			var on_line := a + direction * along
			var off := points[i] - on_line
			if off.length() > max_offset:
				points[i] = on_line + off.normalized() * max_offset
	return points


# Fractal detail between each pair of control points of a hand-shaped path (like the aura's arcs round a body)
static func roughen(control: Array[Vector3], detail := 0.25, min_segment := 0.05) -> Array[Vector3]:
	var points: Array[Vector3] = []
	for i in control.size() - 1:
		var piece := fractal(control[i], control[i + 1], detail, min_segment)
		if i > 0:
			piece.remove_at(0)
		points.append_array(piece)
	return points


# How bright lightning is `into_shape` of the way (0 to 1) through the life of one of its shapes: bright when the shape
# is new, fading fast, with the odd dark frame. Set it as the material's "intensity" every frame.
static func strobe(into_shape: float) -> float:
	var level := lerpf(1.0, 0.3, clampf(into_shape, 0.0, 1.0))
	if randf() < 0.12:
		level *= 0.2
	return level


# Adds one small arc from a to b, drawn the way a strike's bolt is: bent at every scale, a little thinner where it
# lands, with `branches` side branches that thin out and fade. `width` is the glow's half-width, `detail` the biggest
# bend as a share of the length (0.05 runs fairly straight, 0.2 twitches). With max_offset, every point stays within
# that distance of the line from a to b, branches too (for arcs inside a tube or a globe). Call between
# surface_begin(PRIMITIVE_TRIANGLES) and surface_end(); a, b and eye in the mesh's own space.
static func add_arc(target: ImmediateMesh, a: Vector3, b: Vector3, width: float, eye: Vector3, detail := 0.1,
		branches := 1, max_offset := INF) -> void:
	var length := a.distance_to(b)
	if length < 0.0001:
		return
	var main := fractal(a, b, detail, length / 24.0, max_offset)
	var widths := PackedFloat32Array()
	var alphas := PackedFloat32Array()
	for i in main.size():
		widths.append(width * lerpf(1.0, 0.75, float(i) / (main.size() - 1)))
		alphas.append(1.0)
	add_ribbon(target, main, widths, alphas, eye)

	var direction := (b - a) / length
	for n in branches:
		var at := randi_range(int(main.size() * 0.3), int(main.size() * 0.85))
		var axis := direction.cross(Vector3(randf_range(-1, 1), randf_range(-1, 1), randf_range(-1, 1))).normalized()
		if axis.length_squared() < 0.5:
			continue
		var heading := direction.rotated(axis, deg_to_rad(randf_range(20.0, 50.0)))
		var reach := length * randf_range(0.15, 0.35)
		var branch := fractal(main[at], main[at] + heading * reach, 0.15, reach / 10.0)
		var branch_widths := PackedFloat32Array()
		var branch_alphas := PackedFloat32Array()
		for i in branch.size():
			var t := float(i) / (branch.size() - 1)
			if max_offset < INF:
				var on_line := a + direction * (branch[i] - a).dot(direction)
				var off := branch[i] - on_line
				if off.length() > max_offset:
					branch[i] = on_line + off.normalized() * max_offset
			branch_widths.append(widths[at] * lerpf(0.55, 0.15, t))
			branch_alphas.append(lerpf(0.8, 0.0, t))
		add_ribbon(target, branch, branch_widths, branch_alphas, eye)


# Adds a camera-facing ribbon along points to a mesh between surface_begin(PRIMITIVE_TRIANGLES) and surface_end().
# widths are half-widths per point (the glow's edge), alphas fade it per point. UV.y runs 0..1 across for the shader.
static func add_ribbon(target: ImmediateMesh, points: Array[Vector3], widths: PackedFloat32Array,
		alphas: PackedFloat32Array, eye: Vector3) -> void:
	if points.size() < 2:
		return
	var left: Array[Vector3] = []
	var right: Array[Vector3] = []
	for i in points.size():
		var along := points[mini(i + 1, points.size() - 1)] - points[maxi(i - 1, 0)]
		var across := along.cross(eye - points[i])
		if across.length_squared() < 0.0000001:
			across = along.cross(Vector3.UP)
		across = across.normalized() * widths[i]
		left.append(points[i] - across)
		right.append(points[i] + across)
	for i in points.size() - 1:
		var a0 := Color(1, 1, 1, alphas[i])
		var a1 := Color(1, 1, 1, alphas[i + 1])
		_vertex(target, left[i], 0.0, a0)
		_vertex(target, right[i], 1.0, a0)
		_vertex(target, right[i + 1], 1.0, a1)
		_vertex(target, left[i], 0.0, a0)
		_vertex(target, right[i + 1], 1.0, a1)
		_vertex(target, left[i + 1], 0.0, a1)


static func _vertex(target: ImmediateMesh, at: Vector3, across: float, color: Color) -> void:
	target.surface_set_color(color)
	target.surface_set_uv(Vector2(0.0, across))
	target.surface_add_vertex(at)
