extends CanvasLayer
# Overlay: speed and damage, the controls, a pause menu (Menu button) and the diagnostics panel (View button) with FPS,
# frame times, renderer, adapter, native-library status, controller and save state. Keeps running while paused.

signal menu_action(action)

var diag_visible := true
var paused := false
var _diag: Label
var _status: Label
var _toast: Label
var _toast_left := 0.0
var _menu: PanelContainer
var _buttons := []


func _ready():
	pause_mode = Node.PAUSE_MODE_PROCESS
	layer = 10
	var root := Control.new()
	root.anchor_right = 1.0
	root.anchor_bottom = 1.0
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(root)
	var diag_panel := PanelContainer.new()
	diag_panel.rect_position = Vector2(16, 16)
	diag_panel.self_modulate = Color(1, 1, 1, 0.82)
	root.add_child(diag_panel)
	_diag = Label.new()
	_diag.name = "Diagnostics"
	diag_panel.add_child(_diag)
	_status = Label.new()
	_status.name = "Status"
	_status.anchor_top = 1.0
	_status.anchor_bottom = 1.0
	_status.margin_left = 16
	_status.margin_top = -86
	root.add_child(_status)
	var hint := Label.new()
	hint.anchor_left = 1.0
	hint.anchor_right = 1.0
	hint.anchor_top = 1.0
	hint.anchor_bottom = 1.0
	hint.margin_left = -330
	hint.margin_top = -120
	hint.align = Label.ALIGN_RIGHT
	hint.text = "RT drive · LT brake/reverse · L stick steer\nR stick look · A handbrake · X hold: repair\nB reset · Y lights · RB camera\nMenu pause · View diagnostics"
	hint.modulate = Color(1, 1, 1, 0.75)
	root.add_child(hint)
	_toast = Label.new()
	_toast.anchor_left = 0.5
	_toast.anchor_right = 0.5
	_toast.margin_left = -200
	_toast.margin_right = 200
	_toast.margin_top = 24
	_toast.align = Label.ALIGN_CENTER
	root.add_child(_toast)
	_menu = PanelContainer.new()
	_menu.anchor_left = 0.5
	_menu.anchor_right = 0.5
	_menu.anchor_top = 0.5
	_menu.anchor_bottom = 0.5
	_menu.margin_left = -130
	_menu.margin_right = 130
	_menu.margin_top = -110
	_menu.margin_bottom = 110
	_menu.visible = false
	root.add_child(_menu)
	var box := VBoxContainer.new()
	_menu.add_child(box)
	var title := Label.new()
	title.text = "PAUSED"
	title.align = Label.ALIGN_CENTER
	box.add_child(title)
	for item in [["Resume", "resume"], ["Reset truck", "reset"], ["Repair truck", "repair"], ["Diagnostics on/off", "diagnostics"], ["Save now", "save"]]:
		var b := Button.new()
		b.text = item[0]
		b.connect("pressed", self, "_on_menu", [item[1]])
		box.add_child(b)
		_buttons.append(b)


func _on_menu(action: String):
	if action == "resume":
		set_paused(false)
	elif action == "diagnostics":
		toggle_diagnostics()
	emit_signal("menu_action", action)


func set_paused(on: bool):
	paused = on
	get_tree().paused = on
	_menu.visible = on
	if on and not _buttons.empty():
		_buttons[0].grab_focus()


func toggle_diagnostics():
	diag_visible = not diag_visible
	_diag.get_parent().visible = diag_visible


func toast(text: String, seconds := 2.5):
	_toast.text = text
	_toast_left = seconds


func _process(delta):
	if Input.is_action_just_pressed("pause"):
		set_paused(not paused)
	if Input.is_action_just_pressed("diagnostics"):
		toggle_diagnostics()
	_toast_left -= delta
	_toast.visible = _toast_left > 0.0


func show_status(speed_kmh: float, damage_pct: float, view: String, best: float):
	_status.text = "%3d km/h    damage %3d%%    camera %s\nbest %d km/h" % [int(speed_kmh), int(damage_pct), view, int(best)]


func show_diagnostics(d: Dictionary):
	if not diag_visible:
		return
	_diag.text = PoolStringArray([
		"NOVA PROVING GROUND · Godot %s · %s" % [d.get("engine", ""), d.get("os", "")],
		"FPS %d (min %d, 5 s)   frame %.1f ms   physics %.1f ms" % [d.get("fps", 0), d.get("fps_min", 0), d.get("frame_ms", 0.0), d.get("physics_ms", 0.0)],
		"draw calls %d   vertices %d   objects %d" % [d.get("draw_calls", 0), d.get("vertices", 0), d.get("objects", 0)],
		"renderer %s   %s" % [d.get("driver", ""), d.get("adapter", "")],
		"resolution %s   video mem %.0f MB   static mem %.0f MB" % [d.get("resolution", ""), d.get("video_mem_mb", 0.0), d.get("static_mem_mb", 0.0)],
		"deformation: %s" % d.get("native", ""),
		"mesh updates %d   body vertices %d   damage %.0f%%" % [d.get("mesh_updates", 0), d.get("body_vertices", 0), d.get("damage_pct", 0.0)],
		"controller: %s" % d.get("controller", ""),
		"audio %d Hz   save: %s" % [d.get("mix_rate", 0), d.get("save", "")],
		"assets: Kenney (CC0) truck, track, forest, tents, sounds",
	]).join("\n")
