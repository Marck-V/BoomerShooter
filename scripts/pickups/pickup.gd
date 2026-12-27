extends Node3D
class_name BasePickup

@export_enum("Health", "Ammo", "Points") var type: String
@export_category("Weapon Type") 
@export_enum("pistol","shotgun","rifle","flamethrower","lightning") var weapon_id: String ## Only assign this if this is an Ammo pickup
@export_category("Variables")
@export var points_amount = 500
@export var healing_amount = 25
@export var ammo_amount = 100
@onready var mesh_instance_3d: MeshInstance3D = $MeshInstance3D

var model_scale = Vector3.ONE
var gold_bar_scale_factor = 0.1
var health_scale_factor = 0.35   # the medkit is about 2 m across in its model: about 0.7 m here
var ammo_scale = 2

var player_inside := false   # the player is standing in this pickup (only tracked for medkits)
var base_y = 0.0
var t = 0.0

var ammo_paths = {
	"pistol": "res://models/weapons/pistol_ammo_mesh.tscn",
	"shotgun": "res://models/weapons/shotgun_ammo_mesh.tscn",
	"rifle": "res://models/weapons/rifle_ammo_mesh.tscn",
	"flamethrower": "res://models/weapons/flamethrower_ammo.glb",   # the gas canister from the flamethrower's model
	"lightning": ""   # built in code: one of the gun's glass vials, see _make_vial()
}

# Weapons that borrow another weapon's ammo model get it tinted in their colour (none do at the moment)
var ammo_tints = {}

# The halo behind an ammo pickup, where it should not be the usual orange
var ammo_halos = {
	"lightning": Color(0.2, 0.5, 1.0, 0.55)
}

var model_paths = {
	"Health": "res://scenes/props/medkit.tscn",
	"Points" : "res://scenes/props/psx_gold_bar.tscn"
}

var scale_map = {
	"Health": Vector3(health_scale_factor, health_scale_factor, health_scale_factor),
	"Ammo": Vector3(ammo_scale, ammo_scale, ammo_scale),
	"Points": Vector3(gold_bar_scale_factor, gold_bar_scale_factor, gold_bar_scale_factor)
}

var glow_colors = {
	"Health": Color(0.2, 1.0, 0.35),
	"Ammo": Color(1.0, 0.7, 0.2),
	"Points": Color(1.0, 0.85, 0.2)
}

var model_instance: Node3D
var glow_instance: MeshInstance3D


func _ready() -> void:
	$Area3D.body_exited.connect(_on_area_3d_body_exited)
	mesh_instance_3d.visible = false
	base_y = position.y
	_build_model()


# Pickups placed from a map entity get their properties (type, weapon_id...) after _ready has already run,
# so the model is rebuilt then; otherwise every map pickup would show the scene's default type.
func _func_godot_apply_properties(_properties: Dictionary) -> void:
	if is_node_ready():
		_build_model()


func _build_model() -> void:
	if model_instance:
		model_instance.queue_free()
		model_instance = null
	arc_mesh = null
	if type == "Ammo" and weapon_id == "lightning":
		model_instance = _make_vial()
	else:
		var model_scene
		if type == "Ammo":
			model_scene = load(ammo_paths[weapon_id]) if ammo_paths.has(weapon_id) else load(ammo_paths["shotgun"])
		else:
			model_scene = load(model_paths[type]) if model_paths.has(type) else load(model_paths["Points"])
		model_instance = model_scene.instantiate()
	model_instance.scale = scale_map.get(type, scale_map["Points"])
	if type == "Ammo" and ammo_tints.has(weapon_id):
		_tint(model_instance, ammo_tints[weapon_id])
	add_child(model_instance)
	_build_glow()


# ---------------------------
# Lightning ammo: one of the glass vials from the side of the lightning gun
# ---------------------------
# A glass tube between two copper caps, a nub on each end and lightning rattling around inside, standing upright. The
# proportions are the gun's vial's, scaled up. The tube (copper and glass) is one mesh built once and shared by every
# lightning pickup. The lightning is drawn the way the gun's shot is (LightningBolt.add_arc): a fresh shape every few
# hundredths of a second, cap to cap or from a cap onto the glass, branching out to the glass and strobing as it fades,
# and the vial jolts a little when it strikes the glass. Only vials near the camera draw new shapes.
const LightningBolt = preload("res://scripts/weapons/lightning_bolt.gd")
const VIAL_RADIUS := 0.038
const VIAL_HALF := 0.095            # half the length of the glass
const VIAL_CAP_RADIUS := 0.0455
const VIAL_CAP_LENGTH := 0.036
const VIAL_NUB_RADIUS := 0.02
const VIAL_ARC_WIDTH := 0.02                    # half-width of the arc's glow, in the vial's units
const VIAL_ARC_ENERGY := 4.5
const VIAL_ARC_DETAIL := 0.3                    # twitchier than the shot's long bolt: it is crammed into a tube
const VIAL_ARC_TIME := Vector2(0.05, 0.1)       # how long each shape lasts, at random between these
const VIAL_STRIKE_CHANCE := 0.3                 # a shape that runs from a cap onto the glass instead of cap to cap
const VIAL_JOLT := 0.006                        # how far the vial twitches when the lightning hits the glass
const VIAL_REDRAW_RANGE := 30.0                 # metres: further off a vial keeps its last shape (still strobing)

static var vial_mesh: ArrayMesh

var arc_mesh: ImmediateMesh
var arc_material: ShaderMaterial
var arc_time := 0.0                             # how long the current shape lasts
var arc_age := 0.0


func _make_vial() -> Node3D:
	if vial_mesh == null:
		vial_mesh = _build_vial_mesh()
	var root := Node3D.new()
	var instance := MeshInstance3D.new()
	instance.mesh = vial_mesh
	instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	root.add_child(instance)
	arc_mesh = ImmediateMesh.new()
	arc_material = LightningBolt.new_material(VIAL_ARC_ENERGY)
	var arcs := MeshInstance3D.new()
	arcs.mesh = arc_mesh
	arcs.material_override = arc_material
	arcs.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	root.add_child(arcs)
	arc_time = 0.0
	arc_age = 0.0
	return root


func _update_arc(delta: float) -> void:
	arc_age += delta
	if arc_age >= arc_time:
		arc_age = 0.0
		arc_time = randf_range(VIAL_ARC_TIME.x, VIAL_ARC_TIME.y)
		_draw_arc()
	arc_material.set_shader_parameter("intensity", LightningBolt.strobe(arc_age / arc_time))


# A new shape, in the vial's own space, its ribbons turned to the camera: from one cap (either end) to the other, or now
# and then from a cap to a spot on the glass, with a branch or two clamped to the glass so they strike it
func _draw_arc() -> void:
	var camera := get_viewport().get_camera_3d()
	if camera == null or camera.global_position.distance_to(global_position) > VIAL_REDRAW_RANGE:
		return
	var eye := model_instance.global_transform.affine_inverse() * camera.global_position
	var inner := VIAL_HALF - 0.004
	var reach := VIAL_RADIUS - 0.006               # as far from the middle as the lightning goes and stays in the glass
	var end := 1.0 if randf() < 0.5 else -1.0
	var from := Vector3(0.0, -inner * end, 0.0)
	var to := Vector3(0.0, inner * end, 0.0)
	var limit := reach
	var strikes := randf() < VIAL_STRIKE_CHANCE
	if strikes:
		var side := Vector2.from_angle(randf() * TAU) * reach
		to = Vector3(side.x, randf_range(-0.5, 0.6) * inner * end, side.y)
		limit = reach * 0.4                        # the line itself runs to the wall, so it may stray less from it
	arc_mesh.clear_surfaces()
	arc_mesh.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
	LightningBolt.add_arc(arc_mesh, from, to, VIAL_ARC_WIDTH, eye, VIAL_ARC_DETAIL, randi_range(1, 2), limit)
	arc_mesh.surface_end()
	model_instance.position = Vector3.ZERO
	if strikes or randf() < 0.3:
		var kick := Vector2.from_angle(randf() * TAU) * VIAL_JOLT
		model_instance.position = Vector3(kick.x, 0.0, kick.y)


static func _build_vial_mesh() -> ArrayMesh:
	var mesh := ArrayMesh.new()

	var copper := SurfaceTool.new()
	copper.begin(Mesh.PRIMITIVE_TRIANGLES)
	var cap := CylinderMesh.new()
	cap.top_radius = VIAL_CAP_RADIUS
	cap.bottom_radius = VIAL_CAP_RADIUS
	cap.height = VIAL_CAP_LENGTH
	cap.radial_segments = 12
	cap.rings = 1
	var nub := SphereMesh.new()
	nub.radius = VIAL_NUB_RADIUS
	nub.height = VIAL_NUB_RADIUS * 2.0
	nub.radial_segments = 6
	nub.rings = 3
	for end in [-1.0, 1.0]:
		copper.append_from(cap, 0, Transform3D(Basis.IDENTITY, Vector3(0.0, end * (VIAL_HALF + VIAL_CAP_LENGTH * 0.5), 0.0)))
		copper.append_from(nub, 0, Transform3D(Basis.IDENTITY, Vector3(0.0, end * (VIAL_HALF + VIAL_CAP_LENGTH + VIAL_NUB_RADIUS * 0.6), 0.0)))
	copper.commit(mesh)
	var copper_material := StandardMaterial3D.new()
	copper_material.albedo_color = Color(0.93, 0.55, 0.30)
	copper_material.metallic = 0.5
	copper_material.roughness = 0.4
	mesh.surface_set_material(0, copper_material)

	var glass := CylinderMesh.new()
	glass.top_radius = VIAL_RADIUS
	glass.bottom_radius = VIAL_RADIUS
	glass.height = VIAL_HALF * 2.0
	glass.radial_segments = 12
	glass.rings = 1
	glass.cap_top = true
	glass.cap_bottom = true
	var glass_arrays := glass.get_mesh_arrays()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, glass_arrays)
	var glass_material := StandardMaterial3D.new()
	glass_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	glass_material.cull_mode = BaseMaterial3D.CULL_DISABLED
	glass_material.albedo_color = Color(0.5, 0.75, 1.0, 0.2)
	glass_material.roughness = 0.05
	glass_material.emission_enabled = true
	glass_material.emission = Color(0.5, 0.75, 1.0)
	glass_material.emission_energy_multiplier = 0.3
	mesh.surface_set_material(1, glass_material)

	return mesh


# Soft camera-facing halo behind the model, tinted by pickup type
func _build_glow() -> void:
	if glow_instance:
		glow_instance.queue_free()
	var color: Color = glow_colors.get(type, glow_colors["Points"])
	if type == "Ammo" and ammo_halos.has(weapon_id):
		color = ammo_halos[weapon_id]
	var mat := ShaderMaterial.new()
	mat.shader = load("res://shaders/pickups/pickup_glow.gdshader")
	mat.set_shader_parameter("glow_color", color)
	mat.render_priority = -1
	var quad := QuadMesh.new()
	var bounds := _model_bounds()
	var glow_size: float = clamp(bounds.size.length() * 1.2, 0.9, 1.5)
	quad.size = Vector2(glow_size, glow_size)
	quad.material = mat
	glow_instance = MeshInstance3D.new()
	glow_instance.mesh = quad
	glow_instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	glow_instance.position = bounds.get_center()
	add_child(glow_instance)


# Bounds of the visible model in the pickup's local space, so the glow sits on the model's center
func _model_bounds() -> AABB:
	var result := AABB()
	var first := true
	for node in model_instance.find_children("*", "MeshInstance3D", true, false):
		var mi := node as MeshInstance3D
		if mi.mesh == null:
			continue
		var xf := model_instance.transform
		var n: Node = mi
		var chain: Array[Transform3D] = []
		while n != model_instance:
			chain.append((n as Node3D).transform)
			n = n.get_parent()
		for i in range(chain.size() - 1, -1, -1):
			xf = xf * chain[i]
		var box := xf * mi.mesh.get_aabb()
		result = box if first else result.merge(box)
		first = false
	return result


func _tint(root: Node, color: Color) -> void:
	var overlay := FX.unshaded(color, true, true)
	for node in root.find_children("*", "MeshInstance3D", true, false):
		(node as MeshInstance3D).material_overlay = overlay


func _process(delta):
	t += delta

	# A medkit walked over at full health is left alone: only while the player is standing in it (tracked by the
	# area's enter and exit signals) does it wait to be needed, so nothing runs for the medkits the player is not on
	if type == "Health" and player_inside and GlobalVariables.player and GlobalVariables.player.health < 100:
		_on_area_3d_body_entered(GlobalVariables.player)
		return

	if arc_mesh:
		_update_arc(delta)

	rotate_y(0.5 * delta)
	position.y = base_y + sin(t) * 0.1
	rotation.x = sin(t * 1.3) * 0.05
	rotation.z = sin(t * 1.7) * 0.05
	
func _on_area_3d_body_entered(body: Node3D) -> void:
	if not body.is_in_group("Player"):
		return
	player_inside = true
		
	match type:
		"Ammo":
			GlobalVariables.add_ammo(weapon_id, GlobalVariables.pickup_ammo_amount(weapon_id, ammo_amount))
			Audio.play("assets/audio/sfx/weapons/reload.mp3")
		"Health":
			# Already at full health: a medkit would be wasted, so it stays where it is for later
			if body.health >= 100:
				return
			GlobalVariables.add_health(healing_amount)
			if body.has_method("play_heal_flash"):
				body.play_heal_flash()
			Audio.play("assets/audio/sfx/pickups/health_pickup.mp3")
		"Points":
			GlobalVariables.add_points(points_amount)
			Audio.play("assets/audio/sfx/pickups/money_pickup.mp3")

	Checkpoints.mark_gone(self)
	queue_free()


func _on_area_3d_body_exited(body: Node3D) -> void:
	if body.is_in_group("Player"):
		player_inside = false
