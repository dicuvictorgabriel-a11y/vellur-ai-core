extends Reference
# Mesh deformation backend. Uses NOVA's native GDNative library (native/nova_native.c, built for the Xbox with
# llvm-mingw) when it loads, and the GDScript implementation below otherwise. `backend` says which one runs; the
# diagnostics overlay shows it, so a native library that fails to load on the console is reported, never hidden.

const NATIVE_SCRIPT = "res://native/nova_native.gdns"
const NATIVE_LIBRARY = "res://native/nova_native.gdnlib"

var native = null
var backend = "gdscript"
var native_info = "native library not loaded: GDScript fallback"
var _probe = null


func _init(allow_native := true):
	if not allow_native:
		native_info = "native library disabled: GDScript"
	elif not ResourceLoader.exists(NATIVE_LIBRARY) or not ResourceLoader.exists(NATIVE_SCRIPT):
		native_info = "native library not packaged: GDScript fallback"
	else:
		# Open the library first: NativeScript.new() on a library that cannot load raises a script error that would
		# abort this function, so the fallback must be decided before it is called.
		_probe = GDNative.new()
		_probe.library = load(NATIVE_LIBRARY)
		if _probe.initialize():
			var obj = load(NATIVE_SCRIPT).new()
			if obj != null and obj.has_method("deform"):
				native = obj
				backend = "native"
				native_info = str(obj.info())
		else:
			native_info = "native library failed to load on %s: GDScript fallback" % OS.get_name()


func deform(vertices: PoolVector3Array, point: Vector3, direction: Vector3, radius: float, depth: float) -> PoolVector3Array:
	if native:
		return native.deform(vertices, point, direction, radius, depth)
	var out := PoolVector3Array(vertices)
	var d := direction.normalized()
	if radius <= 0.0 or d == Vector3.ZERO:
		return out
	for i in range(out.size()):
		var dist := out[i].distance_to(point)
		if dist < radius:
			var f := 1.0 - dist / radius
			out[i] = out[i] + d * (depth * f * f)
	return out


func relax(vertices: PoolVector3Array, rest: PoolVector3Array, amount: float) -> PoolVector3Array:
	if native:
		return native.relax(vertices, rest, amount)
	var a := clamp(amount, 0.0, 1.0)
	var out := PoolVector3Array(vertices)
	if out.size() == rest.size():
		for i in range(out.size()):
			out[i] = out[i].linear_interpolate(rest[i], a)
	return out


func normals(vertices: PoolVector3Array, indices: PoolIntArray) -> PoolVector3Array:
	if native:
		return native.normals(vertices, indices)
	var acc := []
	acc.resize(vertices.size())
	for i in range(acc.size()):
		acc[i] = Vector3.ZERO
	var t := 0
	while t + 2 < indices.size():
		var a := indices[t]
		var b := indices[t + 1]
		var c := indices[t + 2]
		var n := (vertices[c] - vertices[a]).cross(vertices[b] - vertices[a])
		acc[a] += n
		acc[b] += n
		acc[c] += n
		t += 3
	var out := PoolVector3Array()
	out.resize(vertices.size())
	for i in range(acc.size()):
		out[i] = acc[i].normalized() if acc[i].length() > 1e-12 else Vector3.UP
	return out


func damage(vertices: PoolVector3Array, rest: PoolVector3Array) -> float:
	if native:
		return native.damage(vertices, rest)
	if vertices.size() == 0 or vertices.size() != rest.size():
		return 0.0
	var s := 0.0
	for i in range(vertices.size()):
		s += vertices[i].distance_to(rest[i])
	return s / vertices.size()
