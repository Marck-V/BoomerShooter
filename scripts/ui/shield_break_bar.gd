extends Control

# While the shield is broken: a small bar at the bottom middle of the screen that fills up until the shield is back.
# Hidden the rest of the time. Added to the HUD in code; it reads the player's offhand shield.

const BAR_SIZE := Vector2(160.0, 8.0)
const BOTTOM := 34.0                    # distance from the bottom of the screen to the bar's centre line
const BACK := Color(0.08, 0.06, 0.1, 1.0)
const BORDER := Color(0.0, 0.0, 0.0, 1.0)
const FILL := Color(1.0, 0.78, 0.2, 1.0)   # the shield rim's yellow

var player: Node
var progress := -1.0


func _ready() -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	set_anchors_and_offsets_preset(Control.PRESET_CENTER_BOTTOM)
	offset_left = -BAR_SIZE.x * 0.5
	offset_right = BAR_SIZE.x * 0.5
	offset_top = -BOTTOM - BAR_SIZE.y * 0.5
	offset_bottom = -BOTTOM + BAR_SIZE.y * 0.5
	visible = false


func _process(_delta: float) -> void:
	var shield = player.get("offhand_shield") if player != null else null
	progress = shield.break_progress() if shield != null and shield.has_method("break_progress") else -1.0
	visible = progress >= 0.0
	if visible:
		queue_redraw()


func _draw() -> void:
	var rect := Rect2(Vector2.ZERO, BAR_SIZE)
	draw_rect(rect, BACK)
	draw_rect(Rect2(rect.position, Vector2(rect.size.x * progress, rect.size.y)), FILL)
	draw_rect(rect, BORDER, false, 2.0)
