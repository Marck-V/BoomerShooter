@tool
extends Node3D
class_name ArchiveProp

# A prop of the Archive (level 3): bookshelf bays, the toppled stack, the card catalogue, the terminal, the cage lamp.
# Modelled in tools/assetgen/archive_props.py, which writes one .glb per prop with its collision boxes (Godot makes them
# static bodies) and one shared texture atlas. Every prop gets the one material, archive_props_material.tres.
# Placed in TrenchBroom as archive_* entities; the front faces the entity's angle.
#
# A bookshelf entity is a wall of bays: `count` side by side, centred on the entity, `tiers` stacked up from it. Each bay
# picks one of the bay designs from where it stands (so a wall doesn't repeat, and stays the same every time the level
# loads). `ladder` is the bottom bay, counted from the left as you face the row, that has a rolling ladder. A wall is
# drawn as one MultiMesh per design and collides as one box, so a hall lined with hundreds of bays stays cheap.

const MATERIAL := preload("res://models/archive_props/archive_props_material.tres")
const GENERATED := &"archive_prop_part"
const BAY_HEIGHT := 3.125            # one bay; tiers stack this far apart
const BAY_DEPTH := 0.52

static var _mesh_cache := {}         # PackedScene -> its Mesh, for the MultiMeshes

@export var models: Array[PackedScene] = []
@export var ladder_model: PackedScene
@export var spacing := 2.25          # metres between bays: a bay with its side panels, 72 map units
# FuncGodot sets an entity's properties after the node has entered the tree, so changing one rebuilds the prop
@export var count := 1:
	set(value):
		count = value
		_rebuild()
@export var tiers := 1:
	set(value):
		tiers = value
		_rebuild()
@export var ladder := 0:             # 0: no ladder
	set(value):
		ladder = value
		_rebuild()
@export var variant := 0:            # 1..models.size(): always that design; 0: picked per bay from its position
	set(value):
		variant = value
		_rebuild()
@export var prop_scale := 1.0:       # uniform scale (the hall's lamps hang high up and are drawn bigger)
	set(value):
		prop_scale = value
		_rebuild()


func _ready() -> void:
	_build()


func _rebuild() -> void:
	if is_inside_tree():
		_build()


func _build() -> void:
	for child in get_children():
		if child.has_meta(GENERATED):
			child.free()
	if models.is_empty():
		return
	if ladder_model:
		_build_wall()
		return
	var n := maxi(count, 1)
	var seed_from := hash(Vector3i((global_position * 4.0).round()))
	var previous := -1
	for i in n:
		var model := _pick(i, seed_from, previous)
		previous = models.find(model)
		if ladder == i + 1 and ladder_model:
			model = ladder_model
		var part := model.instantiate()
		part.set_meta(GENERATED, true)
		add_child(part)
		part.position = Vector3(((n - 1) * 0.5 - i) * spacing * prop_scale, 0.0, 0.0)   # bay 1 on the left seen from the front
		part.scale = Vector3.ONE * prop_scale
		_dress(part)


func _build_wall() -> void:
	var n := maxi(count, 1)
	var seed_from := hash(Vector3i((global_position * 4.0).round()))
	var placed := {}                 # PackedScene -> Array of Transform3D
	for tier in maxi(tiers, 1):
		var previous := -1
		for i in n:
			var at := Transform3D(Basis.from_scale(Vector3.ONE * prop_scale),
					Vector3(((n - 1) * 0.5 - i) * spacing, tier * BAY_HEIGHT, 0.0) * prop_scale)
			if tier == 0 and ladder == i + 1:
				var part := ladder_model.instantiate()
				part.set_meta(GENERATED, true)
				add_child(part)
				part.transform = at
				_dress(part)
				continue
			var model := _pick(i + tier * n, seed_from, previous)
			previous = models.find(model)
			if not placed.has(model):
				placed[model] = []
			placed[model].append(at)
	for model: PackedScene in placed:
		var multimesh := MultiMesh.new()
		multimesh.transform_format = MultiMesh.TRANSFORM_3D
		multimesh.mesh = _mesh_of(model)
		multimesh.instance_count = placed[model].size()
		for k in multimesh.instance_count:
			multimesh.set_instance_transform(k, placed[model][k])
		var drawn := MultiMeshInstance3D.new()
		drawn.multimesh = multimesh
		drawn.material_override = MATERIAL
		drawn.set_meta(GENERATED, true)
		add_child(drawn)
	var body := StaticBody3D.new()
	body.collision_layer = PhysicsLayers.ENVIRONMENT
	body.collision_mask = 0
	body.set_meta(GENERATED, true)
	var shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(n * spacing, maxi(tiers, 1) * BAY_HEIGHT, BAY_DEPTH) * prop_scale
	shape.shape = box
	shape.position = Vector3(0.0, maxi(tiers, 1) * BAY_HEIGHT * 0.5, -BAY_DEPTH * 0.5) * prop_scale
	body.add_child(shape)
	add_child(body)


static func _mesh_of(model: PackedScene) -> Mesh:
	if not _mesh_cache.has(model):
		var scene := model.instantiate()
		var found := scene.find_children("*", "MeshInstance3D", true, false)
		_mesh_cache[model] = (found[0] as MeshInstance3D).mesh if not found.is_empty() else null
		scene.free()
	return _mesh_cache[model]


func _pick(i: int, seed_from: int, previous: int) -> PackedScene:
	if variant > 0:
		return models[clampi(variant - 1, 0, models.size() - 1)]
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_from + i * 7919
	var pick := rng.randi_range(0, models.size() - 1)
	if pick == previous and models.size() > 1:     # no two neighbours alike
		pick = (pick + 1 + rng.randi_range(0, models.size() - 2)) % models.size()
	return models[pick]


# One material for every mesh, and the imported collision on the Environment layer (bullets, line of sight and the
# navigation bake all look for it there)
func _dress(node: Node) -> void:
	if node is MeshInstance3D:
		(node as MeshInstance3D).material_override = MATERIAL
	elif node is StaticBody3D:
		(node as StaticBody3D).collision_layer = PhysicsLayers.ENVIRONMENT
		(node as StaticBody3D).collision_mask = 0
	for child in node.get_children():
		_dress(child)
