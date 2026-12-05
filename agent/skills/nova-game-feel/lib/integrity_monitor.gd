extends Node
# Runtime integrity monitor for a Godot 3.6 game's own headless tests. Project-independent (NOVA skill nova-game-feel).
#
# Add it next to the player, then play (scripted input, bots on) for a long time and assert report() is clean:
#   var mon = IntegrityMonitor.new()
#   mon.setup(player, {"floor_y": -0.05, "eye_min": 0.9, "eye_max": 1.8, "bounds": Vector2(30, 30)})
#   add_child(mon)
#   ... play N physics frames ...
#   assert(mon.problems().empty())
# It samples every physics frame while the player is alive: below the floor, outside the playable bounds, camera inside
# solid geometry (collision layer mask `solid_mask`), camera height out of range. Nothing here moves the player:
# a monitor that "fixes" what it sees would hide the defect it exists to catch.

var player: Spatial
var camera: Camera
var opts := {"floor_y": -0.05, "eye_min": 0.0, "eye_max": 0.0, "bounds": Vector2.ZERO, "solid_mask": 1}
var frames := 0
var counts := {"below_floor": 0, "out_of_bounds": 0, "camera_in_solid": 0, "eye_out_of_range": 0}
var first := {}     # problem -> {"frame": n, "position": [...]}
var min_y := INF


func setup(p: Spatial, options := {}, cam: Camera = null):
	player = p
	camera = cam if cam != null else _find_camera(p)
	for k in options.keys():
		opts[k] = options[k]


func _find_camera(n: Node):
	if n is Camera:
		return n
	for c in n.get_children():
		var found = _find_camera(c)
		if found != null:
			return found
	return null


func _alive() -> bool:
	if player.has_method("is_alive"):
		return player.is_alive()
	var d = player.get("dead")
	return d == null or not d


func _physics_process(_delta):
	if player == null or not is_instance_valid(player) or get_tree().paused or not _alive():
		return
	frames += 1
	var o: Vector3 = player.global_transform.origin
	min_y = min(min_y, o.y)
	if o.y < float(opts["floor_y"]):
		_note("below_floor", o)
	var b: Vector2 = opts["bounds"]
	if b != Vector2.ZERO and (abs(o.x) > b.x or abs(o.z) > b.y):
		_note("out_of_bounds", o)
	if camera != null:
		var c: Vector3 = camera.global_transform.origin
		var hits: Array = player.get_world().direct_space_state.intersect_point(c, 4, [player], int(opts["solid_mask"]))
		if not hits.empty():
			_note("camera_in_solid", c)
		if float(opts["eye_max"]) > 0.0:
			var eye: float = c.y - o.y
			if eye < float(opts["eye_min"]) or eye > float(opts["eye_max"]):
				_note("eye_out_of_range", o)


func _note(kind: String, at: Vector3):
	counts[kind] += 1
	if not first.has(kind):
		first[kind] = {"frame": frames, "position": [stepify(at.x, 0.01), stepify(at.y, 0.01), stepify(at.z, 0.01)]}


func problems() -> Array:
	var out := []
	for k in counts.keys():
		if counts[k] > 0:
			out.append("%s: %d frame(s), first at frame %d %s" % [k, counts[k], first[k]["frame"], str(first[k]["position"])])
	return out


func report() -> Dictionary:
	return {"frames": frames, "counts": counts, "first": first, "min_y": min_y if min_y < INF else 0.0, "problems": problems()}
