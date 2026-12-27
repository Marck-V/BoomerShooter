extends LevelBase

# Level 3, the first level of the Archive, built from trenchbroom/maps/level_03.map. The building and baking are in LevelBase;
# its look is the archive environment and ArchiveBackdrop.
#
# Coming from level 2 through the hand boss's tear, the player drops in through a tear under the start room's ceiling,
# which seals itself behind them.

const ARRIVAL_TEAR_SIZE := Vector2(3.2, 4.4)
const ARRIVAL_OPEN_TIME := 0.35      # it rips open fast: the player is already falling through
const ARRIVAL_HOLD := 1.0
const ARRIVAL_CLOSE_TIME := 1.1
const PLAYER_HEIGHT := 1.9           # the player is lifted so their head stays clear of the ceiling
const CEILING_GAP := 0.25            # the tear hangs this far under the ceiling
const MAX_DROP := 6.0


func _level_ready() -> void:
	if LevelPortal.arrived_by_tear:
		LevelPortal.arrived_by_tear = false
		_arrive_through_tear()


func _arrive_through_tear() -> void:
	var floor_point := player.global_position
	var up := PhysicsLayers.surface_ray(get_tree(), floor_point + Vector3.UP * 0.5, floor_point + Vector3.UP * (MAX_DROP + PLAYER_HEIGHT + 1.0))
	var ceiling_y: float = up.position.y if not up.is_empty() else floor_point.y + MAX_DROP + PLAYER_HEIGHT
	var tear := WorldTear.create(ARRIVAL_TEAR_SIZE)
	add_child(tear)
	tear.global_position = Vector3(floor_point.x, ceiling_y - CEILING_GAP, floor_point.z)
	tear.rotation = Vector3(PI * 0.5, player.rotation_target.y, 0.0)   # flat, facing down, its length along the player's view
	tear.flash = 2.0
	var drop := clampf(ceiling_y - CEILING_GAP - PLAYER_HEIGHT - floor_point.y - 0.2, 0.0, MAX_DROP)
	player.global_position = floor_point + Vector3.UP * drop
	player.velocity = Vector3.DOWN * 2.0
	var life := tear.open_to(1.0, ARRIVAL_OPEN_TIME)
	life.tween_interval(ARRIVAL_HOLD)
	life.tween_method(tear._set_amount, 1.0, 0.0, ARRIVAL_CLOSE_TIME).set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_IN)
	life.tween_callback(tear.queue_free)
