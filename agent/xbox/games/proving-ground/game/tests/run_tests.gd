extends SceneTree
# Headless gameplay tests, run by `nova-xbox test` with Godot's headless editor on the server:
#   godot --no-window --path <project> --script res://tests/run_tests.gd
# Prints "N/M checks passed" and exits 0 only when all pass. They prove game logic, imported assets and physics on
# Linux; they never prove that the game runs on the console.

const Terrain = preload("res://scripts/terrain.gd")
const Deformer = preload("res://scripts/deformer.gd")
const SaveData = preload("res://scripts/save_data.gd")
const ControlsScript = preload("res://scripts/controls.gd")
const MODEL = preload("res://assets/kenney/models/vehicle-truck-red.glb")

var passed := 0
var total := 0
var failures := []
var main
var step := "start"
var frames := 0
var marks := {}


func check(name: String, ok: bool, detail := ""):
	total += 1
	if ok:
		passed += 1
		print("ok   ", name)
	else:
		failures.append(name)
		print("FAIL ", name, "  ", detail)


func close(a: Vector3, b: Vector3, eps := 1e-4) -> bool:
	return a.distance_to(b) <= eps


func _initialize():
	ControlsScript.install()
	var missing := []
	for a in ControlsScript.ACTIONS:
		if not InputMap.has_action(a):
			missing.append(a)
	check("every controller action is bound", missing.empty(), str(missing))
	check("menus navigate with the D-pad, A confirms, B goes back", _has_button("ui_down", JOY_DPAD_DOWN) and _has_button("ui_up", JOY_DPAD_UP) and _has_button("ui_accept", JOY_XBOX_A) and _has_button("ui_cancel", JOY_XBOX_B))
	check("triggers drive, the stick steers", _has_axis("accelerate", JOY_ANALOG_R2) and _has_axis("brake", JOY_ANALOG_L2) and _has_axis("steer_left", JOY_AXIS_0))

	check("terrain is flat on the proving ground, just below the track", abs(Terrain.height(0, 0) + Terrain.FLAT_DEPTH) < 1e-4 and abs(Terrain.height(40, 60) + Terrain.FLAT_DEPTH) < 1e-4)
	var hill := 0.0
	for i in range(36):
		var a := i * TAU / 36.0
		hill = max(hill, abs(Terrain.height(cos(a) * 140.0, sin(a) * 140.0)))
	check("terrain has hills around it", hill > 4.0, str(hill))
	check("terrain height is deterministic", Terrain.height(77.7, -91.3) == Terrain.height(77.7, -91.3))

	var g = Deformer.new(false)
	check("GDScript deformation backend selected when native is off", g.backend == "gdscript")
	var pts := PoolVector3Array([Vector3(0, 0, 0), Vector3(0.25, 0, 0), Vector3(2, 0, 0)])
	var d: PoolVector3Array = g.deform(pts, Vector3.ZERO, Vector3(0, -2, 0), 0.5, 0.1)
	check("dent moves the impact vertex by the full depth", close(d[0], Vector3(0, -0.1, 0)), str(d[0]))
	check("dent falls off smoothly", close(d[1], Vector3(0.25, -0.025, 0)), str(d[1]))
	check("vertices outside the radius stay put", close(d[2], pts[2]))
	var r: PoolVector3Array = g.relax(d, pts, 0.5)
	check("repair moves halfway back", close(r[0], Vector3(0, -0.05, 0)), str(r[0]))
	check("damage measures mean displacement", abs(g.damage(d, pts) - (0.1 + 0.025) / 3.0) < 1e-5, str(g.damage(d, pts)))
	var tri := PoolVector3Array([Vector3(0, 0, 0), Vector3(1, 0, 0), Vector3(0, 0, 1)])
	var n: PoolVector3Array = g.normals(tri, PoolIntArray([0, 1, 2]))
	check("normals follow Godot's clockwise front faces", close(n[0], Vector3.UP), str(n[0]))

	var nat = Deformer.new(true)
	check("deformer reports why it uses its backend", nat.native_info != "")
	var native_optional := OS.get_environment("NOVA_NATIVE_OPTIONAL") == "1"
	check("native GDNative library loads (" + nat.native_info + ")", nat.backend == "native" or native_optional)
	if nat.backend == "native":
		var big := PoolVector3Array()
		var idx := PoolIntArray()
		var rng := RandomNumberGenerator.new()
		rng.seed = 11
		for i in range(300):
			big.append(Vector3(rng.randf_range(-1, 1), rng.randf_range(-1, 1), rng.randf_range(-1, 1)))
			idx.append(i)
		var a1: PoolVector3Array = nat.deform(big, Vector3(0.2, 0.1, 0), Vector3(1, 0, 0), 0.8, 0.2)
		var a2: PoolVector3Array = g.deform(big, Vector3(0.2, 0.1, 0), Vector3(1, 0, 0), 0.8, 0.2)
		var n1: PoolVector3Array = nat.normals(a1, idx)
		var n2: PoolVector3Array = g.normals(a2, idx)
		var same := true
		for i in range(big.size()):
			same = same and close(a1[i], a2[i]) and close(n1[i], n2[i], 1e-3)
		check("native and GDScript deformation agree", same)
		check("native and GDScript damage agree", abs(nat.damage(a1, big) - g.damage(a2, big)) < 1e-5)
		check("native relax agrees", close(nat.relax(a1, big, 0.3)[5], g.relax(a2, big, 0.3)[5]))

	var model = MODEL.instance()
	var parts := []
	for c in model.get_children():
		parts.append(c.name)
	check("imported truck has a body and four wheels", model.has_node("body") and model.has_node("wheel-front-left") and model.has_node("wheel-back-right"), str(parts))
	var body: MeshInstance = model.get_node("body")
	var arrays: Array = body.mesh.surface_get_arrays(0)
	var verts: PoolVector3Array = arrays[Mesh.ARRAY_VERTEX]
	check("imported body mesh has its vertices", verts.size() >= 500, str(verts.size()))
	var mat = body.get_surface_material(0)
	if mat == null:
		mat = body.mesh.surface_get_material(0)
	check("imported body is textured", mat is SpatialMaterial and mat.albedo_texture != null)
	var idx2: PoolIntArray = arrays[Mesh.ARRAY_INDEX] if arrays[Mesh.ARRAY_INDEX] != null else PoolIntArray()
	var mine: PoolVector3Array = g.normals(verts, idx2)
	var theirs: PoolVector3Array = arrays[Mesh.ARRAY_NORMAL]
	var agree := 0.0
	for i in range(verts.size()):
		agree += mine[i].dot(theirs[i])
	check("recomputed normals match the imported ones", agree / max(1, verts.size()) > 0.9, str(agree / max(1, verts.size())))
	model.free()

	var s = SaveData.new()
	s.data["best_speed_kmh"] = 123.5
	s.data["impacts"] = 7
	check("save data writes", s.save())
	var s2 = SaveData.new()
	check("save data reads back", s2.load_data() and s2.data["best_speed_kmh"] == 123.5 and int(s2.data["impacts"]) == 7)

	main = load("res://scenes/main.tscn").instance()
	main.allow_native = not native_optional
	root.add_child(main)
	check("world builds: terrain, truck, camera, overlay", main.terrain.vertex_count > 10000 and main.vehicle != null and main.camera != null and main.hud != null)
	check("truck deformation uses the native library", main.vehicle.deformer.backend == "native" or native_optional)
	check("3D engine sound is looping", main.vehicle._engine.stream.loop and main.vehicle._engine is AudioStreamPlayer3D)
	main.vehicle.input_enabled = false
	step = "settle"


func _has_axis(action: String, axis: int) -> bool:
	for e in InputMap.get_action_list(action):
		if e is InputEventJoypadMotion and e.axis == axis:
			return true
	return false


func _has_button(action: String, button: int) -> bool:
	for e in InputMap.get_action_list(action):
		if e is InputEventJoypadButton and e.button_index == button:
			return true
	return false


func _iteration(_delta):
	frames += 1
	var v = main.vehicle if main else null
	match step:
		"settle":
			if frames >= 90:
				var o: Vector3 = v.global_transform.origin
				check("truck rests on the ground", o.y > -0.2 and o.y < 1.5, str(o))
				check("truck stays upright", v.global_transform.basis.y.y > 0.95)
				v.reset_to(Transform(Basis(), Vector3(-25.0, 0.6, -20.0)))
				marks["start"] = Vector3(-25.0, 0.6, -20.0)
				step = "drive"
				frames = 0
		"drive":
			v.drive(1.0, 0.0, 0.0, false, _delta)
			if frames >= 180:
				var o: Vector3 = v.global_transform.origin
				check("throttle accelerates the truck", v.speed_kmh() > 20.0, "%.1f km/h" % v.speed_kmh())
				check("truck drives forwards (+Z of the model)", o.z - marks["start"].z > 8.0, str(o - marks["start"]))
				v.reset_to(Transform(Basis(), Vector3(-25.0, 0.6, -20.0)))
				step = "steer"
				frames = 0
		"steer":
			v.drive(0.8, 0.0, 1.0 if frames > 30 else 0.0, false, _delta)
			if frames >= 150:
				var o: Vector3 = v.global_transform.origin
				check("steering right turns to the truck's right", o.x < -27.0, str(o))
				v.reset_to(Transform(Basis(), Vector3(-10.0, 0.6, 30.0)))
				marks["updates"] = v.mesh_updates
				step = "crash"
				frames = 0
		"crash":
			v.drive(1.0, 0.0, 0.0, false, _delta)
			if v.impacts > 0 or frames > 400:
				check("hitting the wall registers an impact", v.impacts > 0, "z=%.1f speed=%.1f" % [v.global_transform.origin.z, v.speed_kmh()])
				check("the impact dents the body mesh", v.damage > 0.0005 and v.mesh_updates > marks["updates"], "damage %f" % v.damage)
				step = "repair"
				frames = 0
		"repair":
			v.drive(0.0, 0.0, 0.0, true, _delta)
			v.repair_step(1.0 / 60.0)
			if frames >= 240:
				check("holding repair restores the rest shape", v.damage < 0.0005, "damage %f" % v.damage)
				var d: Dictionary = main.collect_diagnostics()
				check("diagnostics report fps, renderer and native backend", d.has("fps") and d.has("driver") and d.has("native_backend") and d.has("draw_calls"))
				main.write_diagnostics()
				check("diagnostics file is written", File.new().file_exists("user://diagnostics.json"))
				main.hud.set_paused(true)
				check("pause menu pauses the game", paused)
				check("the pause menu opens with a button already selected (controller focus)", main.hud._buttons[0].has_focus())
				step = "menu_dpad"
				frames = 0
		"menu_dpad":
			if frames == 2:              # the menu's container lays out its buttons on the next frames
				_pad_button(JOY_DPAD_DOWN)
			elif frames >= 4:
				check("D-pad down moves the menu selection", main.hud._buttons[1].has_focus(), _focused())
				_pad_button(JOY_DPAD_UP)
				step = "menu_accept"
				frames = 0
		"menu_accept":
			if frames == 2:
				check("D-pad up returns to Resume", main.hud._buttons[0].has_focus(), _focused())
				_pad_button(JOY_XBOX_A)
			elif frames >= 4:
				check("A activates the selected item (Resume unpauses)", not paused)
				return _finish()
	return false


# Controller input exactly as the console delivers it: joypad events through Godot's input pipeline (no mouse).
func _pad_button(button: int):
	for pressed in [true, false]:
		var e := InputEventJoypadButton.new()
		e.device = 0
		e.button_index = button
		e.pressed = pressed
		Input.parse_input_event(e)
	Input.flush_buffered_events()   # headless Godot buffers input until a window flush that never comes


func _focused() -> String:
	for b in main.hud._buttons:
		if b.has_focus():
			return "focus on " + b.text
	return "nothing has focus"


func _finish() -> bool:
	print("%d/%d checks passed" % [passed, total])
	if not failures.empty():
		print("failed: ", failures)
	quit(0 if passed == total else 1)
	return true
