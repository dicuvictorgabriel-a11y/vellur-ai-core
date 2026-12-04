extends Spatial
# NOVA - Proving Ground: Godot 3.6 engine demonstration for Xbox (docs/XBOX-ENGINES.md).
# Builds the world in code: lit, fogged sky; textured procedural terrain; Kenney's textured glTF track, forest and tents;
# crash walls and loose barrels (physics); light poles; a spatial ambient sound; the deformable truck; the chase camera;
# the overlay with diagnostics; save data. Diagnostics are also written to user://diagnostics.json every 5 seconds.

const Controls = preload("res://scripts/controls.gd")
const Terrain = preload("res://scripts/terrain.gd")
const Vehicle = preload("res://scripts/vehicle.gd")
const ChaseCamera = preload("res://scripts/chase_camera.gd")
const Hud = preload("res://scripts/hud.gd")
const SaveData = preload("res://scripts/save_data.gd")
const TRACK_STRAIGHT = preload("res://assets/kenney/models/track-straight.glb")
const TRACK_CORNER = preload("res://assets/kenney/models/track-corner.glb")
const TRACK_BUMP = preload("res://assets/kenney/models/track-bump.glb")
const FOREST = preload("res://assets/kenney/models/decoration-forest.glb")
const TENTS = preload("res://assets/kenney/models/decoration-tents.glb")
const AMBIENT_SOUND = preload("res://assets/kenney/audio/engine.ogg")

const START := Transform(Basis(), Vector3(-5.0, 0.6, -8.0))
const CORNER_ROT = [0.0, 90.0, 180.0, 270.0]

var allow_native := true
var terrain
var vehicle
var camera
var hud
var save
var diagnostics := {}
var _fps_window := []
var _diag_timer := 0.0
var _save_timer := 0.0
var _file_timer := 0.0
var _distance := 0.0


func _ready():
	randomize()
	Controls.install()
	_build_environment()
	terrain = Terrain.new()
	terrain.name = "Terrain"
	add_child(terrain)
	terrain.build()
	_build_track()
	_build_props()
	vehicle = Vehicle.new()
	vehicle.name = "Truck"
	add_child(vehicle)
	vehicle.setup(allow_native)
	vehicle.reset_to(START)
	vehicle.connect("impact", self, "_on_impact")
	camera = ChaseCamera.new()
	camera.name = "Camera"
	camera.target = vehicle
	add_child(camera)
	camera.snap()
	save = SaveData.new()
	save.load_data()
	save.data["sessions"] = int(save.data.get("sessions", 0)) + 1
	save.save()
	hud = Hud.new()
	hud.name = "Hud"
	add_child(hud)
	hud.connect("menu_action", self, "_on_menu")
	hud.toast("NOVA Proving Ground · session %d" % save.data["sessions"], 4.0)
	collect_diagnostics()


func _build_environment():
	var env := Environment.new()
	var sky := ProceduralSky.new()
	sky.sky_top_color = Color(0.33, 0.52, 0.82)
	sky.sky_horizon_color = Color(0.75, 0.82, 0.9)
	sky.ground_horizon_color = Color(0.6, 0.62, 0.6)
	sky.sun_latitude = 42.0
	sky.sun_longitude = 145.0
	env.background_mode = Environment.BG_SKY
	env.background_sky = sky
	env.ambient_light_color = Color(0.7, 0.75, 0.85)
	env.ambient_light_energy = 0.55
	env.ambient_light_sky_contribution = 0.7
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 1.05
	env.fog_enabled = true
	env.fog_color = Color(0.72, 0.8, 0.88)
	env.fog_depth_begin = 130.0
	env.fog_depth_end = 340.0
	env.fog_sun_amount = 0.3
	env.glow_enabled = true
	env.glow_intensity = 0.35
	env.glow_bloom = 0.05
	var we := WorldEnvironment.new()
	we.name = "Environment"
	we.environment = env
	add_child(we)
	var sun := DirectionalLight.new()
	sun.name = "Sun"
	sun.rotation_degrees = Vector3(-42.0, 145.0, 0.0)
	sun.light_energy = 1.2
	sun.light_color = Color(1.0, 0.96, 0.88)
	sun.shadow_enabled = true
	sun.directional_shadow_mode = DirectionalLight.SHADOW_PARALLEL_4_SPLITS
	sun.directional_shadow_max_distance = 140.0
	add_child(sun)


func _place(scene: PackedScene, pos: Vector3, rot_deg: float, collide: bool, scale := 1.0) -> Spatial:
	var n: Spatial = scene.instance()
	n.transform = Transform(Basis(Vector3.UP, deg2rad(rot_deg)).scaled(Vector3.ONE * scale), pos)
	add_child(n)
	if collide:
		for mi in _meshes(n):
			mi.create_trimesh_collision()
	return n


func _meshes(n: Node) -> Array:
	var out := []
	if n is MeshInstance:
		out.append(n)
	for c in n.get_children():
		out += _meshes(c)
	return out


func _build_track():
	# A closed loop of 10 m Kenney tiles in the flat middle: two straights of three tiles joined by four corners, with a
	# bump on the right-hand straight.
	for z in [-10.0, 0.0, 10.0]:
		_place(TRACK_STRAIGHT, Vector3(-5.0, 0.0, z), 0.0, true)
		_place(TRACK_STRAIGHT, Vector3(5.0, 0.0, z), 0.0, true)
	_place(TRACK_BUMP, Vector3(5.0, 0.0, 0.0), 0.0, true)
	_place(TRACK_CORNER, Vector3(5.0, 0.0, 20.0), CORNER_ROT[0], true)
	_place(TRACK_CORNER, Vector3(-5.0, 0.0, 20.0), CORNER_ROT[1], true)
	_place(TRACK_CORNER, Vector3(-5.0, 0.0, -20.0), CORNER_ROT[2], true)
	_place(TRACK_CORNER, Vector3(5.0, 0.0, -20.0), CORNER_ROT[3], true)


func _build_props():
	var rng := RandomNumberGenerator.new()
	rng.seed = 2026
	for i in range(34):
		var a := rng.randf() * TAU
		var r := rng.randf_range(95.0, 150.0)
		var x := cos(a) * r
		var z := sin(a) * r
		_place(FOREST, Vector3(x, Terrain.height(x, z) - 0.3, z), rng.randf() * 360.0, false)
	_place(TENTS, Vector3(-32.0, 0.0, -40.0), 30.0, true)
	_place(TENTS, Vector3(32.0, 0.0, -44.0), -20.0, true)
	var concrete := SpatialMaterial.new()
	var noise := OpenSimplexNoise.new()
	noise.period = 6.0
	var tex := NoiseTexture.new()
	tex.noise = noise
	tex.seamless = true
	concrete.albedo_texture = tex
	concrete.albedo_color = Color(0.85, 0.85, 0.82)
	concrete.uv1_scale = Vector3(2, 1, 1)
	concrete.roughness = 0.9
	for i in range(7):
		_block(Vector3(-12.0 + i * 4.0, 1.0, 52.0), Vector3(1.9, 1.0, 0.6), concrete)
	_block(Vector3(36.0, 1.0, 0.0), Vector3(0.6, 1.0, 8.0), concrete)
	_block(Vector3(-36.0, 1.0, 0.0), Vector3(0.6, 1.0, 8.0), concrete)
	var stripe := SpatialMaterial.new()
	stripe.albedo_color = Color(1.0, 0.42, 0.08)
	stripe.roughness = 0.6
	for i in range(10):
		var b := RigidBody.new()
		b.mass = 12.0
		b.translation = Vector3(-4.0 + (i % 5) * 2.0, 0.6 + int(i / 5) * 1.25, 38.0)
		var mi := MeshInstance.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = 0.4
		cyl.bottom_radius = 0.4
		cyl.height = 1.2
		mi.mesh = cyl
		mi.material_override = stripe
		b.add_child(mi)
		var cs := CollisionShape.new()
		var shape := CylinderShape.new()
		shape.radius = 0.4
		shape.height = 1.2
		cs.shape = shape
		b.add_child(cs)
		add_child(b)
	var pole_mat := SpatialMaterial.new()
	pole_mat.albedo_color = Color(0.2, 0.2, 0.22)
	pole_mat.metallic = 0.6
	for p in [Vector3(-22, 0, 28), Vector3(22, 0, 28), Vector3(22, 0, -28), Vector3(-22, 0, -28)]:
		var pole := MeshInstance.new()
		var m := CylinderMesh.new()
		m.top_radius = 0.12
		m.bottom_radius = 0.16
		m.height = 7.0
		pole.mesh = m
		pole.material_override = pole_mat
		pole.translation = p + Vector3(0, 3.5, 0)
		add_child(pole)
		var lamp := OmniLight.new()
		lamp.translation = p + Vector3(0, 7.2, 0)
		lamp.omni_range = 18.0
		lamp.light_energy = 1.6
		lamp.light_color = Color(1.0, 0.78, 0.5)
		add_child(lamp)
	var hum := AudioStreamPlayer3D.new()
	var s: AudioStream = AMBIENT_SOUND.duplicate()
	s.loop = true
	hum.stream = s
	hum.pitch_scale = 0.45
	hum.unit_db = -2.0
	hum.unit_size = 4.0
	hum.max_distance = 45.0
	hum.translation = Vector3(-32.0, 1.0, -40.0)
	hum.autoplay = true
	add_child(hum)


func _block(pos: Vector3, half: Vector3, mat: Material):
	var body := StaticBody.new()
	body.translation = pos
	var mi := MeshInstance.new()
	var cube := CubeMesh.new()
	cube.size = half * 2.0
	mi.mesh = cube
	mi.material_override = mat
	body.add_child(mi)
	var cs := CollisionShape.new()
	var box := BoxShape.new()
	box.extents = half
	cs.shape = box
	body.add_child(cs)
	add_child(body)


func _on_impact(strength: float, damage_pct: float):
	save.data["impacts"] = int(save.data.get("impacts", 0)) + 1
	if strength > 7.0:
		hud.toast("IMPACT %.0f m/s · damage %d%%" % [strength, int(damage_pct)], 1.5)


func _on_menu(action: String):
	if action == "reset":
		vehicle.reset_to(START)
		camera.snap()
	elif action == "repair":
		vehicle.vertices = PoolVector3Array(vehicle.rest_vertices)
		vehicle._commit_mesh()
	elif action == "save":
		_store()
		hud.toast("saved" if save.last_error == "" else save.last_error)
	if action != "diagnostics" and action != "save":
		hud.set_paused(false)


func _store():
	save.data["best_speed_kmh"] = max(float(save.data.get("best_speed_kmh", 0.0)), vehicle.top_speed)
	save.data["repairs"] = int(save.data.get("repairs", 0)) + vehicle.repairs
	vehicle.repairs = 0
	save.data["distance_km"] = float(save.data.get("distance_km", 0.0)) + _distance / 1000.0
	_distance = 0.0
	save.save()


func _notification(what):
	if what == NOTIFICATION_WM_FOCUS_OUT or what == NOTIFICATION_WM_QUIT_REQUEST:
		if save and vehicle:
			_store()


func _physics_process(delta):
	_distance += vehicle.linear_velocity.length() * delta
	if Input.is_action_just_pressed("reset") or vehicle.global_transform.origin.y < -25.0:
		vehicle.reset_to(START)
		camera.snap()


func _process(delta):
	_fps_window.append(Engine.get_frames_per_second())
	if _fps_window.size() > 300:
		_fps_window.pop_front()
	hud.show_status(vehicle.speed_kmh(), vehicle.damage_percent(), camera.VIEWS[camera.view]["name"],
			max(float(save.data.get("best_speed_kmh", 0.0)), vehicle.top_speed))
	_diag_timer += delta
	if _diag_timer >= 0.5:
		_diag_timer = 0.0
		collect_diagnostics()
		hud.show_diagnostics(diagnostics)
	_file_timer += delta
	if _file_timer >= 5.0:
		_file_timer = 0.0
		write_diagnostics()
	_save_timer += delta
	if _save_timer >= 20.0:
		_save_timer = 0.0
		_store()


func collect_diagnostics() -> Dictionary:
	var fps_min := 0
	if not _fps_window.empty():
		fps_min = int(_fps_window.min())
	var drivers := ["GLES3", "GLES2"]
	var drv := OS.get_current_video_driver()
	diagnostics = {
		"engine": Engine.get_version_info().get("string", ""),
		"os": OS.get_name(),
		"fps": int(Engine.get_frames_per_second()),
		"fps_min": fps_min,
		"frame_ms": Performance.get_monitor(Performance.TIME_PROCESS) * 1000.0,
		"physics_ms": Performance.get_monitor(Performance.TIME_PHYSICS_PROCESS) * 1000.0,
		"draw_calls": int(Performance.get_monitor(Performance.RENDER_DRAW_CALLS_IN_FRAME)),
		"vertices": int(Performance.get_monitor(Performance.RENDER_VERTICES_IN_FRAME)),
		"objects": int(Performance.get_monitor(Performance.RENDER_OBJECTS_IN_FRAME)),
		"video_mem_mb": Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / 1048576.0,
		"static_mem_mb": Performance.get_monitor(Performance.MEMORY_STATIC) / 1048576.0,
		"driver": drivers[drv] if drv >= 0 and drv < drivers.size() else str(drv),
		"adapter": "%s / %s" % [VisualServer.get_video_adapter_vendor(), VisualServer.get_video_adapter_name()],
		"resolution": "%dx%d" % [get_viewport().size.x, get_viewport().size.y],
		"native": "%s (%s)" % [vehicle.deformer.backend, vehicle.deformer.native_info],
		"native_backend": vehicle.deformer.backend,
		"mesh_updates": vehicle.mesh_updates,
		"body_vertices": vehicle.rest_vertices.size(),
		"damage_pct": vehicle.damage_percent(),
		"controller": Controls.pad_name(),
		"mix_rate": int(AudioServer.get_mix_rate()),
		"save": "ok (session %d)" % save.data.get("sessions", 0) if save.last_error == "" else save.last_error,
		"terrain_vertices": terrain.vertex_count,
		"uptime_s": OS.get_ticks_msec() / 1000,
	}
	return diagnostics


func write_diagnostics():
	var f := File.new()
	if f.open("user://diagnostics.json", File.WRITE) == OK:
		f.store_string(JSON.print(diagnostics, " "))
		f.close()
