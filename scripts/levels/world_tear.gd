extends Node3D
class_name WorldTear

# A tear in the world with the Archive showing through (shaders/environment/world_tear.gdshader): a tall ragged slit
# of amber light that rips open from a crack, sheds glowing flecks, and lights its surroundings. It stands upright,
# facing +Z; turn the node to lay it flat (level 3's arrival opens one under the start room's ceiling, facing down).
# Use: var tear := WorldTear.create(Vector2(5, 9)); parent.add_child(tear); tear.open_to(1.0, 1.2)

const SHADER: Shader = preload("res://shaders/environment/world_tear.gdshader")
const LIGHT_COLOR := Color(1.0, 0.6, 0.25)
const LIGHT_ENERGY := 3.0
const FLECK_COLOR := Color(4.0, 2.4, 0.8)

var size := Vector2(5.0, 9.0)        # the plane: the slit's length runs along its height
var material: ShaderMaterial
var light: OmniLight3D
var flecks: GPUParticles3D
var amount := 0.0
var flash := 0.0
var tween: Tween


static func create(tear_size: Vector2) -> WorldTear:
	var tear := WorldTear.new()
	tear.size = tear_size
	return tear


func _ready() -> void:
	material = ShaderMaterial.new()
	material.shader = SHADER
	material.render_priority = 20   # after see-through sky geometry, which would otherwise cover it
	material.set_shader_parameter("open", 0.0)
	var quad := QuadMesh.new()
	quad.size = size
	var plane := MeshInstance3D.new()
	plane.mesh = quad
	plane.material_override = material
	plane.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(plane)

	light = OmniLight3D.new()
	light.light_color = LIGHT_COLOR
	light.light_energy = 0.0
	light.omni_range = maxf(size.y * 1.6, 8.0)
	light.position = Vector3(0, 0, 1.2)
	add_child(light)

	flecks = _make_flecks()
	add_child(flecks)


func _process(delta: float) -> void:
	flash = move_toward(flash, 0.0, delta * 2.5)
	material.set_shader_parameter("flash", flash)


# Opens (or closes, towards 0) over `seconds`
func open_to(target: float, seconds: float) -> Tween:
	if tween != null and tween.is_valid():
		tween.kill()
	tween = create_tween()
	tween.tween_method(_set_amount, amount, target, seconds).set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_OUT if target > amount else Tween.EASE_IN)
	return tween


func _set_amount(value: float) -> void:
	amount = value
	material.set_shader_parameter("open", value)
	light.light_energy = LIGHT_ENERGY * value
	flecks.emitting = value > 0.3


# Glowing amber flecks shed from the slit, drifting out on this side and fading
func _make_flecks() -> GPUParticles3D:
	var process := ParticleProcessMaterial.new()
	process.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	process.emission_box_extents = Vector3(size.x * 0.12, size.y * 0.4, 0.05)
	process.direction = Vector3(0, 0, 1)
	process.spread = 70.0
	process.initial_velocity_min = 0.6
	process.initial_velocity_max = 2.2
	process.gravity = Vector3.ZERO
	process.damping_min = 0.5
	process.damping_max = 1.2
	process.scale_min = 0.4
	process.scale_max = 1.0
	var curve := Curve.new()
	curve.add_point(Vector2(0.0, 1.0))
	curve.add_point(Vector2(1.0, 0.0))
	var scale_curve := CurveTexture.new()
	scale_curve.curve = curve
	process.scale_curve = scale_curve
	var quad := QuadMesh.new()
	quad.size = Vector2.ONE * 0.09
	var fleck_material := FX.unshaded(FLECK_COLOR, true, true)
	fleck_material.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	quad.material = fleck_material
	var emitter := GPUParticles3D.new()
	emitter.amount = 48
	emitter.lifetime = 1.6
	emitter.process_material = process
	emitter.draw_pass_1 = quad
	emitter.emitting = false
	emitter.local_coords = false
	emitter.visibility_aabb = AABB(Vector3(-size.x, -size.y * 0.6, -1.0), Vector3(size.x * 2.0, size.y * 1.2, 6.0))
	return emitter
