extends Node
# NOVA Live Game Studio bridge (docs/LIVE-GAME-STUDIO.md). Added by `nova-xbox web` to the browser build only; never
# part of an Xbox package. Twice a second it hands the page a small snapshot of the running game: frame rate, frame
# and physics times, draw calls, memory, current scene, pause state, and nova_state() of the player and probes (the
# same states the rendered playtest reads). The page keeps the last minute of snapshots for feedback evidence.

const PERIOD := 0.5
const MAX_JSON := 6000

var _t := 0.0
var _on := false
var _bad := RegEx.new()


# Godot 3.6's web platform sends the Standard Gamepad's buttons 6 and 7 (LT, RT) to the engine as axes 6 and 7
# (platform/javascript/os_javascript.cpp, process_joypads), but its built-in "standard" mapping expects them as buttons
# b6/b7, so both triggers are lost in browsers, for physical and virtual pads alike. Same mapping with a6/a7, applied
# in the browser build only; nova-live.js rescales the trigger values to the axis range (verified with the real
# engine in autopilot/tests/test_live.py: rest 0, partial and full presses read exactly).
const STANDARD_FIX := "standard,Standard Gamepad Mapping,leftx:a0,lefty:a1,rightx:a2,righty:a3,lefttrigger:a6,righttrigger:a7,a:b0,b:b1,x:b2,y:b3,leftshoulder:b4,rightshoulder:b5,back:b8,start:b9,leftstick:b10,rightstick:b11,dpup:b12,dpdown:b13,dpleft:b14,dpright:b15,guide:b16,platform:Javascript"


func _ready():
	pause_mode = PAUSE_MODE_PROCESS
	_on = OS.has_feature("JavaScript")
	set_process(_on)
	# NaN/inf in a snapshot (e.g. a body's position) would make invalid JSON for the page: replaced by null and flagged,
	# so nova-webcheck and Live Game report "invalid numbers" instead of the bridge throwing every half second.
	_bad.compile("(?<=[:\\[,])\\s*-?(nan|inf)\\b")
	if _on:
		Input.add_joy_mapping(STANDARD_FIX, true)


func _process(delta):
	_t += delta
	if _t < PERIOD:
		return
	_t = 0.0
	var tree := get_tree()
	var scene = tree.current_scene
	var st := {
		"t_ms": OS.get_ticks_msec(),
		"fps": Engine.get_frames_per_second(),
		"frame_ms": stepify(Performance.get_monitor(Performance.TIME_PROCESS) * 1000.0, 0.01),
		"physics_ms": stepify(Performance.get_monitor(Performance.TIME_PHYSICS_PROCESS) * 1000.0, 0.01),
		"draw_calls": int(Performance.get_monitor(Performance.RENDER_DRAW_CALLS_IN_FRAME)),
		"objects": int(Performance.get_monitor(Performance.OBJECT_COUNT)),
		"nodes": int(Performance.get_monitor(Performance.OBJECT_NODE_COUNT)),
		"orphans": int(Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT)),
		"physics_objects": int(Performance.get_monitor(Performance.PHYSICS_3D_ACTIVE_OBJECTS)),
		"static_mb": stepify(Performance.get_monitor(Performance.MEMORY_STATIC) / 1048576.0, 0.1),
		"scene": scene.filename if scene and scene.filename != "" else (scene.name if scene else ""),
		"paused": tree.paused,
		"enemies": tree.get_nodes_in_group("enemies").size(),
		"probes": _probes(tree),
	}
	var text := to_json(st)
	if text.length() > MAX_JSON:
		st.erase("probes")
		st["probes_truncated"] = true
		text = to_json(st)
	if _bad.search(text):
		text = _bad.sub(text, "null", true)
		text = text.substr(0, text.length() - 1) + ",\"invalid_numbers\":true}"
	JavaScript.eval("window.__novaLive && window.__novaLive.state(" + text + ")", true)


func _probes(tree) -> Dictionary:
	var out := {}
	var scene = tree.current_scene
	if scene and scene.has_method("nova_state"):
		out["game"] = scene.nova_state()
	for n in tree.get_nodes_in_group("player"):
		if n.has_method("nova_state"):
			out["player"] = n.nova_state()
			break
	for n in tree.get_nodes_in_group("nova_probe"):
		if n.has_method("nova_state"):
			var key = n.get("nova_probe_name")
			out[str(key) if key else str(n.name)] = n.nova_state()
	return out
