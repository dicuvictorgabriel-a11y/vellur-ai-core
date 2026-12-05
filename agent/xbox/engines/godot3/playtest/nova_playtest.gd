extends Node
# NOVA playtest adapter (docs/GAMECRAFT.md). `nova-xbox playtest` injects this file as an autoload into a STAGED copy of
# a Godot 3.6 project (never into the game's own files or its package) and runs the game with the real renderer
# (Xvfb + Mesa). It replays a scenario of controller input through Input.parse_input_event, so the game's own input
# handlers, InputMap actions and UI focus receive exactly what a physical Xbox controller would send. It records:
#   shots   rendered frames (PNG) of the real viewport
#   snaps   named snapshots of probe states (player/enemies/anything in group "nova_probe")
#   expects pass/fail of simple comparisons between snapshots
#   scene   what the frame is made of: meshes (imported vs primitive), textured materials, skeletons, animations,
#           lights/shadows, particles, sounds playing, camera, visible UI text
#   integrity  sampled every physics frame while the player (group "player") is alive: below the floor, camera inside
#           solid geometry, eye height out of range, and sounds started per frame (stacking). Scenario key
#           "integrity": {"floor_y", "eye_min", "eye_max", "solid_mask", ...} or false (docs/GAME-FEEL.md). Event counts,
#           not concurrent voices: with --fixed-fps audio runs in real time and voice counts are inflated.
# and writes one JSON report. Frame time is fixed (--fixed-fps) so a scenario is reproducible on a slow software GPU.

const BUTTONS = {"a": 0, "b": 1, "x": 2, "y": 3, "lb": 4, "rb": 5, "lt": 6, "rt": 7, "ls": 8, "rs": 9,
	"view": 10, "back": 10, "menu": 11, "start": 11, "up": 12, "down": 13, "left": 14, "right": 15}
const STICKS = {"left": [0, 1], "right": [2, 3]}
const TRIGGER_AXIS = {"lt": 6, "rt": 7}

var scenario := {}
var out_dir := ""
var steps := []
var idx := 0
var wait_frames := 0
var holds := []          # [{"release": [events], "left": frames, "repeat": [events]}]
var report := {"steps": [], "shots": [], "snaps": {}, "expects": [], "scene": {}, "probes_seen": [], "done": false}
var frame := 0
var started_msec := 0
var integ_on := false
var integ := {"floor_y": null, "eye_min": 0.0, "eye_max": 0.0, "solid_mask": 1}
var integrity := {"physics_frames": 0, "player_seen": false, "alive_frames": 0, "below_floor_frames": 0,
	"camera_in_solid_frames": 0, "eye_out_of_range_frames": 0, "first": {}, "start_y": null, "min_y": null,
	"floor_limit": null, "sounds_started": 0, "max_same_sound_per_frame": 0, "worst_sound": "", "sounds": {}}
var _audio_nodes := []
var _audio_seen := {}


func _ready():
	pause_mode = Node.PAUSE_MODE_PROCESS   # keeps running while the game is paused (menus must still be testable)
	var path := ""
	for a in OS.get_cmdline_args():
		if a.begins_with("--nova-playtest="):
			path = a.substr(16)
		elif a.begins_with("--nova-playtest-out="):
			out_dir = a.substr(20)
	if path == "":
		set_process(false)
		return
	var f := File.new()
	if f.open(path, File.READ) != OK:
		_finish("cannot read scenario " + path)
		return
	var parsed = JSON.parse(f.get_as_text())
	f.close()
	if parsed.error != OK or typeof(parsed.result) != TYPE_DICTIONARY:
		_finish("scenario is not a JSON object")
		return
	scenario = parsed.result
	steps = scenario.get("steps", [])
	var ig = scenario.get("integrity", {})
	integ_on = typeof(ig) != TYPE_BOOL or ig
	if typeof(ig) == TYPE_DICTIONARY:
		for k in ig.keys():
			integ[k] = ig[k]
	if integ_on:
		get_tree().connect("node_added", self, "_on_node_added")
		set_physics_process(true)
	started_msec = OS.get_ticks_msec()
	print("NOVA-PLAYTEST start ", scenario.get("name", "scenario"), " steps=", steps.size())


func _process(_delta):
	frame += 1
	for h in holds.duplicate():
		h["left"] -= 1
		for e in h.get("repeat", []):
			Input.parse_input_event(e)
		if h["left"] <= 0:
			for e in h["release"]:
				Input.parse_input_event(e)
			holds.erase(h)
	Input.flush_buffered_events()
	if wait_frames > 0:
		wait_frames -= 1
		return
	if frame > int(scenario.get("max_frames", 6000)):
		_finish("scenario exceeded max_frames")
		return
	while idx < steps.size() and wait_frames == 0:
		var s = steps[idx]
		idx += 1
		var res = _step(s)
		report["steps"].append({"i": idx, "frame": frame, "step": s, "result": res})
		if typeof(res) == TYPE_STRING and res.begins_with("stop:"):
			_finish(res.substr(5))
			return
	if idx >= steps.size() and wait_frames == 0 and holds.empty():
		report["done"] = true
		_finish("")


# ── runtime integrity ───────────────────────────────────────────────────────────────────────────────────────────────
func _on_node_added(n: Node):
	if n is AudioStreamPlayer or n is AudioStreamPlayer3D or n is AudioStreamPlayer2D:
		_audio_nodes.append(weakref(n))


func _physics_process(_delta):
	if not integ_on or get_tree().paused:
		return
	integrity["physics_frames"] += 1
	_sample_audio()
	var players := get_tree().get_nodes_in_group("player")
	if players.empty() or not (players[0] is Spatial) or not players[0].is_inside_tree():
		return
	var p: Spatial = players[0]
	integrity["player_seen"] = true
	var st: Dictionary = p.nova_state() if p.has_method("nova_state") else {}
	if not bool(st.get("alive", true)) or bool(st.get("vehicle_mode", false)):
		return
	integrity["alive_frames"] += 1
	var o := p.global_transform.origin
	if integrity["start_y"] == null:
		integrity["start_y"] = stepify(o.y, 0.001)
		# Without a declared floor, "fell out of the world" = 10 m below where the player first stood.
		integrity["floor_limit"] = float(integ["floor_y"]) if integ["floor_y"] != null else o.y - 10.0
	integrity["min_y"] = o.y if integrity["min_y"] == null else min(float(integrity["min_y"]), o.y)
	if o.y < float(integrity["floor_limit"]):
		_integrity_note("below_floor_frames", o)
	var cam = get_viewport().get_camera()
	if cam != null and cam.is_inside_tree():
		var c: Vector3 = cam.global_transform.origin
		var space = p.get_world().direct_space_state
		if not space.intersect_point(c, 4, [p], int(integ["solid_mask"])).empty():
			_integrity_note("camera_in_solid_frames", c)
		if float(integ["eye_max"]) > 0.0 and p.is_a_parent_of(cam):
			var eye := c.y - o.y
			if eye < float(integ["eye_min"]) or eye > float(integ["eye_max"]):
				_integrity_note("eye_out_of_range_frames", o)


func _integrity_note(key: String, at: Vector3):
	integrity[key] += 1
	if not integrity["first"].has(key):
		integrity["first"][key] = {"frame": frame, "at": [stepify(at.x, 0.01), stepify(at.y, 0.01), stepify(at.z, 0.01)]}


func _sample_audio():
	var started := {}
	var keep := []
	for w in _audio_nodes:
		var n = w.get_ref()
		if n == null:
			continue
		keep.append(w)
		var id: int = n.get_instance_id()
		if n.playing and not _audio_seen.has(id):
			_audio_seen[id] = true
			var key := "?"
			if n.stream != null:
				key = n.stream.resource_path.get_file() if n.stream.resource_path != "" else n.stream.get_class()
			started[key] = started.get(key, 0) + 1
			integrity["sounds"][key] = integrity["sounds"].get(key, 0) + 1
			integrity["sounds_started"] += 1
		elif not n.playing and _audio_seen.has(id):
			_audio_seen.erase(id)
	_audio_nodes = keep
	for k in started.keys():
		if started[k] > integrity["max_same_sound_per_frame"]:
			integrity["max_same_sound_per_frame"] = started[k]
			integrity["worst_sound"] = k


func _step(s: Dictionary):
	if s.has("wait"):
		wait_frames = max(1, int(s["wait"]))
		return "waited"
	if s.has("button"):
		var b = str(s["button"]).to_lower()
		if not BUTTONS.has(b):
			return "unknown button " + b
		var frames := int(s.get("frames", 2))
		_press(BUTTONS[b], frames)
		wait_frames = frames + int(s.get("then", 2))
		return "pressed"
	if s.has("stick"):
		var st = str(s["stick"]).to_lower()
		if not STICKS.has(st):
			return "unknown stick " + st
		var frames := int(s.get("frames", 30))
		var ax = STICKS[st]
		var press := [_axis(ax[0], float(s.get("x", 0.0))), _axis(ax[1], float(s.get("y", 0.0)))]
		for e in press:
			Input.parse_input_event(e)
		holds.append({"left": frames, "release": [_axis(ax[0], 0.0), _axis(ax[1], 0.0)], "repeat": press})
		wait_frames = frames + 1 if s.get("block", true) else 0
		return "held"
	if s.has("trigger"):
		var t = str(s["trigger"]).to_lower()
		if not TRIGGER_AXIS.has(t):
			return "unknown trigger " + t
		var frames := int(s.get("frames", 10))
		var v := float(s.get("value", 1.0))
		var on := [_axis(TRIGGER_AXIS[t], v), _button(BUTTONS[t], v > 0.5)]
		for e in on:
			Input.parse_input_event(e)
		holds.append({"left": frames, "release": [_axis(TRIGGER_AXIS[t], 0.0), _button(BUTTONS[t], false)], "repeat": [on[0]]})
		wait_frames = frames + 1 if s.get("block", true) else 0
		return "held"
	if s.has("shot"):
		return _shot(str(s["shot"]))
	if s.has("snap"):
		report["snaps"][str(s["snap"])] = _probe_all()
		return "snap"
	if s.has("expect"):
		return _expect(s)
	if s.has("scene"):
		report["scene"] = _scene_stats()
		return "scene"
	if s.has("call"):   # {"call": "group:player", "method": "nova_debug_teleport", "args": [...]}: test hooks only
		var nodes = _nodes(str(s["call"]))
		for n in nodes:
			if n.has_method(str(s.get("method", ""))):
				n.callv(str(s["method"]), s.get("args", []))
		return "called %d" % nodes.size()
	if s.has("quit"):
		return "stop:"
	return "unknown step"


func _press(button: int, frames: int):
	Input.parse_input_event(_button(button, true))
	holds.append({"left": frames, "release": [_button(button, false)], "repeat": []})


func _button(button: int, pressed: bool) -> InputEventJoypadButton:
	var e := InputEventJoypadButton.new()
	e.device = 0
	e.button_index = button
	e.pressed = pressed
	e.pressure = 1.0 if pressed else 0.0
	return e


func _axis(axis: int, value: float) -> InputEventJoypadMotion:
	var e := InputEventJoypadMotion.new()
	e.device = 0
	e.axis = axis
	e.axis_value = clamp(value, -1.0, 1.0)
	return e


func _shot(name: String) -> String:
	var img: Image = get_viewport().get_texture().get_data()
	img.flip_y()
	var file := out_dir.plus_file("%02d-%s.png" % [report["shots"].size() + 1, name.replace("/", "_")])
	var err = img.save_png(file)
	report["shots"].append({"name": name, "file": file.get_file(), "frame": frame, "ok": err == OK,
		"image": _image_metrics(img), "scene": _scene_stats(), "probes": _probe_all()})
	return "shot" if err == OK else "shot failed %d" % err


var _last_samples := []


func _image_metrics(img: Image) -> Dictionary:
	# A 64x36 grid of samples: enough to tell a blank, flat or frozen frame from a rendered scene, without Python deps.
	img.lock()
	var w := img.get_width()
	var h := img.get_height()
	var samples := []
	var sum := 0.0
	var sum2 := 0.0
	var colours := {}
	var edges := 0
	var dark := 0
	for gy in 36:
		var prev_l := -1.0
		for gx in 64:
			var c: Color = img.get_pixel(int((gx + 0.5) * w / 64.0), int((gy + 0.5) * h / 36.0))
			var l := 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b
			samples.append(l)
			sum += l
			sum2 += l * l
			colours["%d%d%d" % [int(c.r * 7), int(c.g * 7), int(c.b * 7)]] = true
			if prev_l >= 0.0 and abs(l - prev_l) > 0.08:
				edges += 1
			if l < 0.04:
				dark += 1
			prev_l = l
	img.unlock()
	var n := float(samples.size())
	var mean := sum / n
	var sd := sqrt(max(0.0, sum2 / n - mean * mean))
	var diff := -1.0
	if _last_samples.size() == samples.size():
		var d := 0.0
		for i in samples.size():
			d += abs(samples[i] - _last_samples[i])
		diff = d / n
	_last_samples = samples
	return {"width": w, "height": h, "mean": stepify(mean, 0.001), "stddev": stepify(sd, 0.001),
		"colours": colours.size(), "edge_ratio": stepify(edges / n, 0.001), "dark_ratio": stepify(dark / n, 0.001),
		"diff_from_previous": stepify(diff, 0.001), "blank": sd < 0.015 or colours.size() < 4}


# ── probes ─────────────────────────────────────────────────────────────────────────────────────────────────────────
func _nodes(sel: String) -> Array:
	if sel.begins_with("group:"):
		return get_tree().get_nodes_in_group(sel.substr(6))
	var n = get_tree().root.get_node_or_null(sel)
	return [n] if n else []


func _probe_all() -> Dictionary:
	var out := {}
	for n in get_tree().get_nodes_in_group("nova_probe"):
		out[_probe_name(n)] = _probe(n)
	for n in get_tree().get_nodes_in_group("player"):
		if not out.has("player"):
			out["player"] = _probe(n)
	var enemies := []
	for n in get_tree().get_nodes_in_group("enemies"):
		enemies.append(_probe(n))
	if not enemies.empty():
		var alive := 0
		var total_hp := 0.0
		for e in enemies:
			if e.get("alive", true):
				alive += 1
			total_hp += float(e.get("health", 0.0))
		out["enemies"] = {"count": enemies.size(), "alive": alive, "health_total": total_hp, "list": enemies.slice(0, 7)}
	out["tree"] = {"paused": get_tree().paused, "scene": get_tree().current_scene.filename if get_tree().current_scene else "",
		"focus": _focus_name()}
	for k in out.keys():
		if not report["probes_seen"].has(k):
			report["probes_seen"].append(k)
	return out


func _probe_name(n: Node) -> String:
	var v = n.get("nova_probe_name")
	return str(v) if v != null and str(v) != "" else n.name


func _probe(n: Node) -> Dictionary:
	var d := {}
	if n.has_method("nova_state"):
		d = n.nova_state()
	if n is Spatial and not d.has("position"):
		d["position"] = n.global_transform.origin
	for k in ["velocity", "health", "alive", "state", "weapon", "ammo", "ads", "score"]:
		if not d.has(k) and n.get(k) != null:
			d[k] = n.get(k)
	for k in d.keys():   # JSON-friendly values
		var v = d[k]
		if v is Vector3:
			d[k] = [stepify(v.x, 0.001), stepify(v.y, 0.001), stepify(v.z, 0.001)]
		elif v is Vector2:
			d[k] = [stepify(v.x, 0.001), stepify(v.y, 0.001)]
		elif v is Object:
			d[k] = str(v)
	return d


var _focus_probe: Control


func _focus_name() -> String:
	# Godot 3: the focus owner is read through any Control in the viewport (Viewport.gui_get_focus_owner is Godot 4)
	if _focus_probe == null:
		_focus_probe = Control.new()
		_focus_probe.mouse_filter = Control.MOUSE_FILTER_IGNORE
		add_child(_focus_probe)
	var c = _focus_probe.get_focus_owner()
	if c == null:
		return ""
	return c.name + ((": " + str(c.text)) if c.get("text") != null else "")


# ── expectations ────────────────────────────────────────────────────────────────────────────────────────────────────
func _lookup(state: Dictionary, path: String):
	var cur = state
	for part in path.split("."):
		if typeof(cur) == TYPE_DICTIONARY and cur.has(part):
			cur = cur[part]
		else:
			return null
	return cur


func _expect(s: Dictionary) -> String:
	var path := str(s["expect"])
	var op := str(s.get("op", "true"))
	var now := _probe_all()
	if path.begins_with("scene."):
		now["scene"] = _scene_stats()
	var cur = _lookup(now, path)
	var prev = null
	if s.has("from"):
		prev = _lookup(report["snaps"].get(str(s["from"]), {}), path)
	var want = s.get("value", s.get("min", 0))
	var ok := false
	var detail := ""
	match op:
		"moved":
			if cur is Array and prev is Array and cur.size() == prev.size():
				var dist := 0.0
				for i in cur.size():
					dist += pow(float(cur[i]) - float(prev[i]), 2)
				dist = sqrt(dist)
				ok = dist >= float(want)
				detail = "moved %.2f" % dist
		"changed":
			ok = cur != null and str(cur) != str(prev)
		"increased":
			ok = cur != null and prev != null and float(cur) > float(prev)
		"decreased":
			ok = cur != null and prev != null and float(cur) < float(prev)
		"eq":
			ok = cur != null and str(cur) == str(want)
		"gt":
			ok = cur != null and float(cur) > float(want)
		"ge":
			ok = cur != null and float(cur) >= float(want)
		"lt":
			ok = cur != null and float(cur) < float(want)
		"true":
			ok = bool(cur) if cur != null else false
		"false":
			ok = cur != null and not bool(cur)
		_:
			detail = "unknown op"
	var name := str(s.get("name", path + " " + op))
	report["expects"].append({"name": name, "ok": ok, "path": path, "op": op, "value": str(cur), "before": str(prev),
		"want": str(want), "detail": detail, "frame": frame})
	print("NOVA-PLAYTEST expect ", "PASS " if ok else "FAIL ", name, " (", str(cur), ") ", detail)
	if not ok and s.get("stop", false):
		return "stop:expectation failed: " + name
	return "pass" if ok else "fail"


# ── what the frame is made of ───────────────────────────────────────────────────────────────────────────────────────
func _scene_stats() -> Dictionary:
	var st := {"meshes": 0, "imported_meshes": 0, "primitive_meshes": 0, "textured_materials": 0, "materials": 0,
		"skeletons": 0, "animation_players": 0, "animations_playing": 0, "lights": 0, "shadow_lights": 0,
		"particles": 0, "particles_emitting": 0, "audio_players": 0, "audio_playing": 0, "labels_visible": 0,
		"environment": false, "camera_fov": 0.0, "primitive_types": {}}
	var cam = get_viewport().get_camera()
	if cam:
		st["camera_fov"] = stepify(cam.fov, 0.01)
	_walk(get_tree().root, st)
	return st


func _walk(n: Node, st: Dictionary):
	if n == self:
		return
	if n is MeshInstance and n.visible and n.is_visible_in_tree() and n.mesh:
		st["meshes"] += 1
		if n.mesh is PrimitiveMesh:
			st["primitive_meshes"] += 1
			var t = n.mesh.get_class()
			st["primitive_types"][t] = st["primitive_types"].get(t, 0) + 1
		else:
			st["imported_meshes"] += 1
		var mats := []
		if n.material_override:
			mats.append(n.material_override)
		for i in n.get_surface_material_count():
			var m = n.get_surface_material(i)
			if m == null and n.mesh.get_surface_count() > i:
				m = n.mesh.surface_get_material(i)
			if m:
				mats.append(m)
		for m in mats:
			st["materials"] += 1
			if m is SpatialMaterial and (m.albedo_texture or m.normal_texture):
				st["textured_materials"] += 1
			elif m is ShaderMaterial:
				st["textured_materials"] += 1
	elif n is Skeleton:
		st["skeletons"] += 1
	elif n is AnimationPlayer:
		st["animation_players"] += 1
		if n.is_playing():
			st["animations_playing"] += 1
	elif n is Light and n.visible:
		st["lights"] += 1
		if n.shadow_enabled:
			st["shadow_lights"] += 1
	elif (n is Particles or n is CPUParticles) and n.visible:
		st["particles"] += 1
		if n.emitting:
			st["particles_emitting"] += 1
	elif n is AudioStreamPlayer or n is AudioStreamPlayer3D:
		st["audio_players"] += 1
		if n.playing:
			st["audio_playing"] += 1
	elif n is Label and n.is_visible_in_tree() and str(n.text).strip_edges() != "":
		st["labels_visible"] += 1
	elif n is WorldEnvironment:
		st["environment"] = true
	for c in n.get_children():
		_walk(c, st)


func _finish(why: String):
	report["stopped"] = why
	report["frames"] = frame
	report["seconds"] = (OS.get_ticks_msec() - started_msec) / 1000.0
	report["video"] = OS.get_video_driver_name(OS.get_current_video_driver())
	report["adapter"] = VisualServer.get_video_adapter_name()
	if report["scene"].empty():
		report["scene"] = _scene_stats()
	report["final"] = _probe_all()
	if integ_on:
		var top := {}
		var names: Array = integrity["sounds"].keys()
		names.sort_custom(self, "_more_played")
		for k in names.slice(0, min(11, names.size() - 1)) if not names.empty() else []:
			top[k] = integrity["sounds"][k]
		var out: Dictionary = integrity.duplicate(true)
		out["sounds"] = top
		out["settings"] = integ
		report["integrity"] = out
	var f := File.new()
	if out_dir != "" and f.open(out_dir.plus_file("report.json"), File.WRITE) == OK:
		f.store_string(JSON.print(report))
		f.close()
	print("NOVA-PLAYTEST end ", "ok" if why == "" else why)
	set_process(false)
	get_tree().quit()


func _more_played(a, b) -> bool:
	return integrity["sounds"][a] > integrity["sounds"][b]
