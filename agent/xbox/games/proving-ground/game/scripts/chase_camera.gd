extends Camera
# Third-person camera: follows the truck smoothly; the right stick orbits around it; RB cycles chase / far / hood views.

const Controls = preload("res://scripts/controls.gd")
const VIEWS = [
	{"name": "chase", "distance": 6.5, "height": 2.4, "look": 1.0},
	{"name": "far", "distance": 12.0, "height": 4.5, "look": 1.0},
	{"name": "hood", "distance": -0.9, "height": 1.55, "look": 1.3},
]

var target: Spatial
var view := 0
var yaw := 0.0
var pitch := 0.0


func _ready():
	set_as_toplevel(true)
	far = 600.0
	fov = 70.0
	current = true


func cycle_view():
	view = (view + 1) % VIEWS.size()


func snap():
	if target:
		global_transform = _desired()


func _desired() -> Transform:
	var v = VIEWS[view]
	var t := target.global_transform
	var fwd := t.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3.FORWARD
	fwd = fwd.rotated(Vector3.UP, yaw)
	var dist: float = v["distance"]
	var height: float = v["height"]
	var look: float = v["look"]
	var pos: Vector3 = t.origin - fwd * dist + Vector3.UP * (height + pitch * 3.0)
	var look_at_point: Vector3 = t.origin + Vector3.UP * look
	if v["name"] == "hood":
		look_at_point = t.origin + fwd * 10.0 + Vector3.UP * look
	var tr := Transform(Basis(), pos)
	return tr.looking_at(look_at_point, Vector3.UP)


func _physics_process(delta):
	if target == null:
		return
	var l: Vector2 = Controls.look()
	if l.length() > 0.05:
		yaw = wrapf(yaw - l.x * delta * 2.2, -PI, PI)
		pitch = clamp(pitch + l.y * delta * 1.2, -0.5, 1.0)
	else:
		yaw = lerp(yaw, 0.0, clamp(delta * 1.2, 0.0, 1.0))
		pitch = lerp(pitch, 0.0, clamp(delta * 1.2, 0.0, 1.0))
	if Input.is_action_just_pressed("camera"):
		cycle_view()
	var want := _desired()
	var k: float = 1.0 if VIEWS[view]["name"] == "hood" else clamp(delta * 6.0, 0.0, 1.0)
	global_transform = global_transform.interpolate_with(want, k)
