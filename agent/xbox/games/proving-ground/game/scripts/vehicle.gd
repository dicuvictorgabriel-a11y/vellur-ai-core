extends VehicleBody
# The truck: Kenney's textured glTF model (imported by Godot's glTF importer) on Godot's raycast vehicle physics.
# Crashes dent the body mesh at the point of impact and rebuild its vertex buffer and normals; holding Repair relaxes it
# back towards the rest shape frame by frame (dynamic vertex buffer updates). Engine, skid and impact sounds are 3D.

signal impact(strength, damage)

const MODEL = preload("res://assets/kenney/models/vehicle-truck-red.glb")
const ENGINE_SOUND = preload("res://assets/kenney/audio/engine.ogg")
const SKID_SOUND = preload("res://assets/kenney/audio/skid.ogg")
const IMPACT_SOUND = preload("res://assets/kenney/audio/impact.ogg")
const Deformer = preload("res://scripts/deformer.gd")
const Controls = preload("res://scripts/controls.gd")

const MAX_ENGINE_FORCE := 210.0
const MAX_BRAKE := 6.0
const MAX_STEER := 0.55
const IMPACT_THRESHOLD := 3.5     # m/s of sudden horizontal velocity change

var deformer
var body_mesh: MeshInstance
var live_mesh: ArrayMesh
var surface_arrays := []
var rest_vertices := PoolVector3Array()
var vertices := PoolVector3Array()
var indices := PoolIntArray()
var body_material: Material
var damage := 0.0
var impacts := 0
var repairs := 0
var top_speed := 0.0
var lights_on := true
var input_enabled := true
var mesh_updates := 0

var _prev_velocity := Vector3.ZERO
var _impact_cooldown := 0.0
var _repairing := false
var _engine: AudioStreamPlayer3D
var _skid: AudioStreamPlayer3D
var _crash: AudioStreamPlayer3D
var _headlights := []
var _wheels := []
var _box_half := Vector3(0.75, 0.42, 1.4)
var _box_centre := Vector3(0, 0.87, 0)


func setup(allow_native := true):
	mass = 90.0
	can_sleep = false
	contact_monitor = true
	contacts_reported = 4
	deformer = Deformer.new(allow_native)
	var model: Spatial = MODEL.instance()
	model.name = "Model"
	add_child(model)
	var col := CollisionShape.new()
	var box := BoxShape.new()
	box.extents = _box_half
	col.shape = box
	col.translation = _box_centre
	add_child(col)
	for n in ["wheel-front-left", "wheel-front-right", "wheel-back-left", "wheel-back-right"]:
		var src: MeshInstance = model.get_node(n)
		var w := VehicleWheel.new()
		w.name = n
		w.translation = src.translation + Vector3(0, 0.12, 0)
		w.use_as_steering = n.begins_with("wheel-front")
		w.use_as_traction = true
		w.wheel_radius = 0.3
		w.wheel_rest_length = 0.12
		w.suspension_travel = 0.18
		w.suspension_stiffness = 55.0
		w.suspension_max_force = 6000.0
		w.damping_compression = 1.9
		w.damping_relaxation = 2.2
		w.wheel_friction_slip = 2.6
		w.wheel_roll_influence = 0.15
		add_child(w)
		model.remove_child(src)
		src.transform = Transform.IDENTITY
		w.add_child(src)
		_wheels.append(w)
	body_mesh = model.get_node("body")
	_prepare_body_mesh()
	_engine = _sound(ENGINE_SOUND, true, -4.0)
	_skid = _sound(SKID_SOUND, true, -80.0)
	_crash = _sound(IMPACT_SOUND, false, 0.0)
	_engine.play()
	_skid.play()
	for x in [-0.45, 0.45]:
		var s := SpotLight.new()
		s.translation = Vector3(x, 0.8, 1.45)
		s.rotation_degrees = Vector3(-8, 180, 0)
		s.spot_range = 38.0
		s.spot_angle = 32.0
		s.light_energy = 2.2
		s.light_color = Color(1.0, 0.95, 0.82)
		add_child(s)
		_headlights.append(s)
	var tail := OmniLight.new()
	tail.translation = Vector3(0, 0.8, -1.55)
	tail.omni_range = 3.0
	tail.light_color = Color(1, 0.1, 0.05)
	tail.light_energy = 0.8
	add_child(tail)


func _sound(stream: AudioStream, loop: bool, db: float) -> AudioStreamPlayer3D:
	var s: AudioStream = stream.duplicate()
	if loop and s is AudioStreamOGGVorbis:
		s.loop = true
	var p := AudioStreamPlayer3D.new()
	p.stream = s
	p.unit_db = db
	p.unit_size = 6.0
	p.max_distance = 120.0
	p.translation = Vector3(0, 0.8, 0.6)
	add_child(p)
	return p


func _prepare_body_mesh():
	var src: Mesh = body_mesh.mesh
	surface_arrays = src.surface_get_arrays(0)
	body_material = body_mesh.get_surface_material(0)
	if body_material == null:
		body_material = src.surface_get_material(0)
	rest_vertices = surface_arrays[Mesh.ARRAY_VERTEX]
	vertices = PoolVector3Array(rest_vertices)
	if surface_arrays[Mesh.ARRAY_INDEX] != null:
		indices = surface_arrays[Mesh.ARRAY_INDEX]
	else:
		indices = PoolIntArray()
		for i in range(rest_vertices.size()):
			indices.append(i)
	surface_arrays[Mesh.ARRAY_TANGENT] = null
	live_mesh = ArrayMesh.new()
	body_mesh.mesh = live_mesh
	_commit_mesh()


func _commit_mesh():
	surface_arrays[Mesh.ARRAY_VERTEX] = vertices
	surface_arrays[Mesh.ARRAY_NORMAL] = deformer.normals(vertices, indices)
	while live_mesh.get_surface_count() > 0:
		live_mesh.surface_remove(0)
	live_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, surface_arrays)
	if body_material:
		live_mesh.surface_set_material(0, body_material)
	mesh_updates += 1
	damage = deformer.damage(vertices, rest_vertices)


func speed_kmh() -> float:
	return linear_velocity.length() * 3.6


func damage_percent() -> float:
	return clamp(damage / 0.06 * 100.0, 0.0, 100.0)


# Dents the body at a point given in the vehicle's local space, pushing inwards along `direction` (local).
func dent(local_point: Vector3, direction: Vector3, strength: float):
	var p := local_point - body_mesh.translation
	var depth: float = clamp(0.03 + strength * 0.022, 0.0, 0.32)
	var radius: float = clamp(0.45 + strength * 0.05, 0.45, 1.1)
	vertices = deformer.deform(vertices, p, direction, radius, depth)
	_commit_mesh()


func repair_step(delta: float):
	if damage < 0.0005:
		if _repairing:
			vertices = PoolVector3Array(rest_vertices)
			_commit_mesh()
			_repairing = false
			repairs += 1
		return
	_repairing = true
	vertices = deformer.relax(vertices, rest_vertices, clamp(delta * 2.5, 0.0, 1.0))
	_commit_mesh()


func reset_to(t: Transform):
	global_transform = t
	linear_velocity = Vector3.ZERO
	angular_velocity = Vector3.ZERO
	_prev_velocity = Vector3.ZERO
	engine_force = 0.0
	brake = 0.0


func set_lights(on: bool):
	lights_on = on
	for l in _headlights:
		l.visible = on


func _physics_process(delta):
	# With input disabled (headless tests, scripted demos) the caller drives through drive().
	if input_enabled:
		drive(Input.get_action_strength("accelerate"), Input.get_action_strength("brake"), Controls.steer(),
				Input.is_action_pressed("handbrake"), delta)
		if Input.is_action_just_pressed("lights"):
			set_lights(not lights_on)
		if Input.is_action_pressed("repair"):
			repair_step(delta)
	_detect_impact(delta)
	_update_audio()


func drive(throttle: float, braking: float, steer_input: float, hand: bool, delta: float):
	var forward_speed := global_transform.basis.z.dot(linear_velocity)
	if braking > 0.05 and forward_speed < 1.0:
		engine_force = -MAX_ENGINE_FORCE * 0.6 * braking     # reverse
		brake = 0.0
	else:
		engine_force = MAX_ENGINE_FORCE * throttle
		brake = MAX_BRAKE * braking
	if hand:
		brake = MAX_BRAKE * 1.5
		engine_force = 0.0
	var limit: float = lerp(MAX_STEER, MAX_STEER * 0.35, clamp(linear_velocity.length() / 30.0, 0.0, 1.0))
	steering = move_toward(steering, -steer_input * limit, delta * 2.4)
	top_speed = max(top_speed, speed_kmh())


func _detect_impact(delta):
	_impact_cooldown = max(0.0, _impact_cooldown - delta)
	var dv := linear_velocity - _prev_velocity
	_prev_velocity = linear_velocity
	var horizontal := Vector3(dv.x, dv.y * 0.25, dv.z)
	var strength := horizontal.length()
	if strength < IMPACT_THRESHOLD or _impact_cooldown > 0.0 or get_colliding_bodies().empty():
		return
	_impact_cooldown = 0.25
	impacts += 1
	# The obstacle lies opposite to the velocity change; dent the box surface on that side, pushing inwards.
	var local_dir := global_transform.basis.xform_inv(-horizontal.normalized())
	var s := Vector3(abs(local_dir.x) / _box_half.x, abs(local_dir.y) / _box_half.y, abs(local_dir.z) / _box_half.z)
	var k := 1.0 / max(s.x, max(s.y, s.z))
	var point := _box_centre + local_dir * k
	dent(point, -local_dir, strength)
	_crash.unit_db = clamp(-12.0 + strength * 1.6, -12.0, 6.0)
	_crash.pitch_scale = rand_range(0.85, 1.15)
	_crash.play()
	Controls.rumble(clamp(strength / 12.0, 0.2, 1.0), clamp(strength / 8.0, 0.3, 1.0), clamp(0.12 + strength * 0.02, 0.15, 0.6))
	emit_signal("impact", strength, damage_percent())


func _update_audio():
	var spd := linear_velocity.length()
	_engine.pitch_scale = clamp(0.65 + spd * 0.045 + abs(engine_force) / MAX_ENGINE_FORCE * 0.25, 0.5, 2.6)
	var slip := 0.0
	for w in _wheels:
		if w.is_in_contact():
			slip = max(slip, 1.0 - w.get_skidinfo())
	_skid.unit_db = linear2db(clamp(slip * min(spd / 6.0, 1.0), 0.0001, 1.0)) - 4.0
