extends Node
# Game audio for Godot 3.6: a bus layout and an event table. Project-independent (NOVA skill nova-game-feel).
#
# Why: audio is a gameplay system. Every sound is an EVENT fired by a gameplay change (a shot, a footstep at a stride
# boundary, a landing, a hit), never by "the state is X this frame". Each event has its own bus, loudness, variations,
# pitch range, voice limit and minimum interval, so a burst of identical events cannot pile up into noise and a
# quiet source file cannot vanish in the mix.
#
#   Master (limiter) <- Music, Ambience, Weapons, Impacts, Movement, UI
#
# Loudness: `levels` (written by `nova-assets audio --write`) holds the measured level of every file. An event's
# `level` is the loudness it should have in the mix; the player gain is `level - measured`. Files are never re-encoded.
#
# Pause: world events pause with the tree (PAUSE_MODE_STOP); UI events keep playing; set_paused() muffles the world
# buses (low-pass) so the pause menu reads as a different space.

const BUSES = ["Music", "Ambience", "Weapons", "Impacts", "Movement", "UI"]
const WORLD_BUSES = ["Ambience", "Weapons", "Impacts", "Movement"]

var events := {}          # name -> spec (see define)
var levels := {}          # "nexus/audio/x.ogg" -> {"level": dB, ...}
var log_events := false   # tests: record every played event
var events_log := []      # [{"e": name, "frame": n, "bus": b, "db": volume}]
var stats := {"played": {}, "stolen": 0, "suppressed": 0}
var _voices := {}         # name -> [players]
var _last_msec := {}      # name -> msec
var _last_frame := {}     # name -> physics frame
var _bag := {}            # name -> shuffled variation indices (no immediate repeats)
var _rng := RandomNumberGenerator.new()


func _init():
	pause_mode = Node.PAUSE_MODE_PROCESS
	_rng.randomize()


static func setup_buses() -> Array:
	# Idempotent: creates the buses once, all sending to Master, and puts a limiter on Master so stacked events
	# never clip the output.
	for name in BUSES:
		if AudioServer.get_bus_index(name) == -1:
			AudioServer.add_bus()
			var i := AudioServer.get_bus_count() - 1
			AudioServer.set_bus_name(i, name)
			AudioServer.set_bus_send(i, "Master")
	var m := AudioServer.get_bus_index("Master")
	var has_limiter := false
	for e in range(AudioServer.get_bus_effect_count(m)):
		if AudioServer.get_bus_effect(m, e) is AudioEffectLimiter:
			has_limiter = true
	if not has_limiter:
		var lim := AudioEffectLimiter.new()
		lim.ceiling_db = -1.0
		lim.threshold_db = -3.0
		AudioServer.add_bus_effect(m, lim)
	for name in WORLD_BUSES:
		var b := AudioServer.get_bus_index(name)
		if AudioServer.get_bus_effect_count(b) == 0:
			var lp := AudioEffectLowPassFilter.new()
			lp.cutoff_hz = 900.0
			AudioServer.add_bus_effect(b, lp)
			AudioServer.set_bus_effect_enabled(b, 0, false)
	return BUSES


func load_levels(path: String):
	var f := File.new()
	if f.open(path, File.READ) != OK:
		return
	var parsed := JSON.parse(f.get_as_text())
	f.close()
	if parsed.error == OK and typeof(parsed.result) == TYPE_DICTIONARY:
		levels = parsed.result.get("levels", {})


# spec: {"streams": [paths], "bus": "Weapons", "level": -16.0 (target loudness, dB), "pitch": [0.95, 1.05],
#        "voices": 4, "interval": 0.03 (s), "spatial": false, "unit_size": 8.0, "max_distance": 70.0, "loop": false}
func define(name: String, spec: Dictionary):
	var s := spec.duplicate(true)
	var streams := []
	var gains := []
	for p in s.get("streams", []):
		var st = load(p)
		if st == null:
			push_warning("audio: missing " + p)
			continue
		if st is AudioStreamOGGVorbis:
			st.loop = bool(s.get("loop", false))
		elif st is AudioStreamSample:
			st.loop_mode = AudioStreamSample.LOOP_FORWARD if s.get("loop", false) else AudioStreamSample.LOOP_DISABLED
		streams.append(st)
		var key := String(p).replace("res://assets/", "")
		var measured = levels.get(key, {}).get("level", null)
		gains.append(float(s.get("level", -18.0)) - float(measured) if measured != null else float(s.get("db", 0.0)))
	s["_streams"] = streams
	s["_gains"] = gains
	events[name] = s
	_voices[name] = []


func has_event(name: String) -> bool:
	return events.has(name)


func _pick(name: String) -> int:
	var n: int = events[name]["_streams"].size()
	if n <= 1:
		return 0
	var bag: Array = _bag.get(name, [])
	if bag.empty():
		for i in range(n):
			bag.append(i)
		for i in range(n - 1, 0, -1):
			var j := _rng.randi_range(0, i)
			var t = bag[i]
			bag[i] = bag[j]
			bag[j] = t
	var idx: int = bag.pop_back()
	_bag[name] = bag
	return idx


# Play an event. `at` is a world position (spatial events) or null. Returns the player or null when suppressed.
func play(name: String, at = null, gain_db := 0.0, pitch_mul := 1.0, parent: Node = null):
	if not events.has(name) or not is_inside_tree():
		return null
	var s: Dictionary = events[name]
	if s["_streams"].empty():
		return null
	var now := OS.get_ticks_msec()
	var frame := Engine.get_physics_frames()
	var interval := int(float(s.get("interval", 0.0)) * 1000.0)
	# Same physics frame = same gameplay moment: one sound, never a stack (e.g. 8 shotgun pellets hitting one wall).
	if _last_frame.get(name, -1) == frame and not s.get("allow_same_frame", false):
		stats["suppressed"] += 1
		return null
	if interval > 0 and now - int(_last_msec.get(name, -100000)) < interval:
		stats["suppressed"] += 1
		return null
	_last_msec[name] = now
	_last_frame[name] = frame
	var live: Array = []
	for v in _voices[name]:
		if v != null and is_instance_valid(v) and v.playing:
			live.append(v)
	var limit := int(s.get("voices", 4))
	while live.size() >= limit:
		var old = live.pop_front()
		old.stop()
		old.queue_free()
		stats["stolen"] += 1
	var idx := _pick(name)
	var p
	if s.get("spatial", false) and at != null:
		p = AudioStreamPlayer3D.new()
		p.unit_size = float(s.get("unit_size", 8.0))
		p.max_distance = float(s.get("max_distance", 70.0))
		p.attenuation_model = AudioStreamPlayer3D.ATTENUATION_INVERSE_DISTANCE
		p.unit_db = s["_gains"][idx] + gain_db
	else:
		p = AudioStreamPlayer.new()
		p.volume_db = s["_gains"][idx] + gain_db
	p.stream = s["_streams"][idx]
	p.bus = String(s.get("bus", "Master"))
	var pr: Array = s.get("pitch", [1.0, 1.0])
	p.pitch_scale = clamp(_rng.randf_range(float(pr[0]), float(pr[1])) * pitch_mul, 0.4, 2.5)
	p.pause_mode = Node.PAUSE_MODE_PROCESS if p.bus == "UI" else Node.PAUSE_MODE_STOP
	var host: Node = parent if parent != null else self
	host.add_child(p)
	if p is AudioStreamPlayer3D:
		p.global_transform.origin = at
	if not s.get("loop", false):
		p.connect("finished", p, "queue_free")
	p.play()
	live.append(p)
	_voices[name] = live
	stats["played"][name] = int(stats["played"].get(name, 0)) + 1
	if log_events:
		events_log.append({"e": name, "frame": frame, "bus": p.bus, "db": p.unit_db if p is AudioStreamPlayer3D else p.volume_db})
	return p


func voices(name: String) -> int:
	var n := 0
	for v in _voices.get(name, []):
		if v != null and is_instance_valid(v) and v.playing:
			n += 1
	return n


func total_voices() -> int:
	var n := 0
	for k in _voices.keys():
		n += voices(k)
	return n


func set_bus_volume(bus: String, linear: float):
	var i := AudioServer.get_bus_index(bus)
	if i >= 0:
		AudioServer.set_bus_volume_db(i, linear2db(clamp(linear, 0.0001, 1.0)))
		AudioServer.set_bus_mute(i, linear <= 0.001)


func set_paused(paused: bool):
	for name in WORLD_BUSES:
		var b := AudioServer.get_bus_index(name)
		if b >= 0 and AudioServer.get_bus_effect_count(b) > 0:
			AudioServer.set_bus_effect_enabled(b, 0, paused)


func stop_all_world():
	for k in _voices.keys():
		if events[k].get("bus", "") == "UI":
			continue
		for v in _voices[k]:
			if v != null and is_instance_valid(v):
				v.stop()
				v.queue_free()
		_voices[k] = []
