extends Reference
# First-person movement for a Godot 3.6 KinematicBody. Project-independent (NOVA skill nova-game-feel).
#
# What it fixes (verified in NEXUS 0.3; NOVA docs/GAME-FEEL.md):
#   * Floor contact flickered on every other frame while standing still: gravity was applied only when
#     is_on_floor() was false and velocity.y was set to -0.1 on the floor, a push too small to touch the floor
#     through the collision margin, so is_on_floor() alternated. 46 % of jump presses were ignored, and the
#     footstep loop restarted 548 times in three minutes.
#   * A box collider snags on edges; a capsule is the standard character shape.
# The pattern used here is the standard one from Godot 3's KinematicBody documentation and from mature FPS
# controllers (Quake-style ground acceleration/friction, limited air control):
#   * gravity every physics step, then move_and_slide_with_snap() with a downward snap while grounded;
#   * acceleration towards the wished velocity on the ground, weaker in the air (air control);
#   * coyote time (jump shortly after walking off a ledge) and a jump buffer (press slightly before landing);
#   * infinite_inertia = false so the player never shoves rigid bodies (a vehicle) through the floor.
#
# Usage:
#   var motor = FpsMotor.new()
#   motor.add_capsule(self)                      # in _ready (CapsuleShape is along Z in Godot 3: rotated upright)
#   motor.step(self, wish_dir_world, jump_pressed, dt)   # in _physics_process; returns events for audio/fx

const CapsuleAxisFix := -PI / 2.0

var radius := 0.38
var height := 1.8
var max_speed := 7.0
var ground_accel := 70.0
var ground_friction := 55.0
var air_accel := 16.0
var gravity := 22.0
var fall_gravity := 26.0
var jump_speed := 7.4
var coyote_time := 0.12
var jump_buffer := 0.15
var snap_length := 0.35
var floor_max_angle := deg2rad(46.0)

var velocity := Vector3.ZERO
var on_floor := false
var _coyote := 0.0
var _buffer := 0.0
var _jumping := false
var _air_time := 0.0
var _fall_speed := 0.0
var stats := {"steps": 0, "floor_steps": 0, "jumps": 0, "jump_requests": 0, "landings": 0}


func add_capsule(body: KinematicBody) -> CollisionShape:
	var shape := CollisionShape.new()
	shape.name = "Capsule"
	var cap := CapsuleShape.new()
	cap.radius = radius
	cap.height = max(0.01, height - 2.0 * radius)   # Godot 3: height excludes the two hemispherical caps
	shape.shape = cap
	shape.rotation = Vector3(CapsuleAxisFix, 0, 0)   # Godot 3 capsules lie along Z; stand it up along Y
	shape.translation = Vector3(0, height * 0.5, 0)
	body.add_child(shape)
	return shape


func reset():
	velocity = Vector3.ZERO
	on_floor = false
	_coyote = 0.0
	_buffer = 0.0
	_jumping = false
	_air_time = 0.0
	_fall_speed = 0.0


# wish: desired horizontal direction in world space, length 0..1 (stick magnitude). speed_scale: crouch/ADS.
# Returns {"jumped": bool, "landed": bool, "fall_speed": float, "ground_speed": float}.
func step(body: KinematicBody, wish: Vector3, jump_pressed: bool, dt: float, speed_scale := 1.0) -> Dictionary:
	var ev := {"jumped": false, "landed": false, "fall_speed": 0.0, "ground_speed": 0.0}
	stats["steps"] += 1
	wish.y = 0.0
	if wish.length() > 1.0:
		wish = wish.normalized()
	var target := wish * max_speed * speed_scale
	var horiz := Vector3(velocity.x, 0, velocity.z)
	if on_floor:
		if wish.length() > 0.01:
			horiz = horiz.move_toward(target, ground_accel * dt)
		else:
			horiz = horiz.move_toward(Vector3.ZERO, ground_friction * dt)
	else:
		# Air control: steer towards the wish, never faster than the ground speed cap.
		var steered := horiz.move_toward(target, air_accel * dt) if wish.length() > 0.01 else horiz
		if steered.length() > max(horiz.length(), max_speed * speed_scale):
			steered = steered.normalized() * max(horiz.length(), max_speed * speed_scale)
		horiz = steered
	velocity.x = horiz.x
	velocity.z = horiz.z

	if jump_pressed:
		_buffer = jump_buffer
		stats["jump_requests"] += 1
	else:
		_buffer = max(0.0, _buffer - dt)
	_coyote = coyote_time if on_floor else max(0.0, _coyote - dt)
	if _buffer > 0.0 and _coyote > 0.0:
		velocity.y = jump_speed
		_buffer = 0.0
		_coyote = 0.0
		_jumping = true
		ev["jumped"] = true
		stats["jumps"] += 1

	velocity.y -= (fall_gravity if velocity.y < 0.0 else gravity) * dt
	var snap := Vector3.DOWN * snap_length if on_floor and not _jumping else Vector3.ZERO
	var was_floor := on_floor
	var pre_fall := -velocity.y
	velocity = body.move_and_slide_with_snap(velocity, snap, Vector3.UP, true, 4, floor_max_angle, false)
	on_floor = body.is_on_floor()
	if on_floor:
		stats["floor_steps"] += 1
		_jumping = false
		if not was_floor:
			ev["landed"] = true
			ev["fall_speed"] = max(_fall_speed, pre_fall)
			stats["landings"] += 1
		_air_time = 0.0
		_fall_speed = 0.0
	else:
		_air_time += dt
		_fall_speed = max(_fall_speed, -velocity.y)
		if body.is_on_ceiling() and velocity.y > 0.0:
			velocity.y = 0.0
	ev["ground_speed"] = Vector2(velocity.x, velocity.z).length() if on_floor else 0.0
	return ev


# External vertical impulse (jump pad, explosion): leaves the floor without the snap pulling the body back down.
func launch(vertical_speed: float):
	velocity.y = vertical_speed
	_jumping = true
	_coyote = 0.0
	on_floor = false


func air_time() -> float:
	return _air_time
