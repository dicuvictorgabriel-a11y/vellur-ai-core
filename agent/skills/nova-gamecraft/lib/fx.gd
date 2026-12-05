extends Reference
# Short-lived combat effects built from engine primitives (CPUParticles, unshaded additive quads, OmniLights).
# Each effect frees itself. CPUParticles avoid GPU particle shader compilation stalls on first use.

# Optional sprites: put PNGs at these paths (e.g. Kenney Starter Kit FPS burst.png / blob_shadow.png, CC0, imported
# with nova-assets); without them a soft procedural disc is used, so the library works in any Godot 3 project.
const TEXTURES = {"burst": "res://assets/fx/burst.png", "scorch": "res://assets/fx/scorch.png", "glow": "res://assets/fx/glow.png"}

const MAX_SCORCH := 24


static func tex(kind: String) -> Texture:
	var key := "nova_fx_" + kind
	if Engine.has_meta(key):
		return Engine.get_meta(key)
	var t: Texture = null
	var path: String = TEXTURES[kind]
	if ResourceLoader.exists(path):
		t = load(path)
	else:
		t = _disc(64, kind == "scorch")
	Engine.set_meta(key, t)
	return t


static func _disc(size: int, dark: bool) -> ImageTexture:
	var img := Image.new()
	img.create(size, size, false, Image.FORMAT_RGBA8)
	img.lock()
	var c := Vector2(size, size) * 0.5
	for y in range(size):
		for x in range(size):
			var d: float = clamp(Vector2(x + 0.5, y + 0.5).distance_to(c) / (size * 0.5), 0.0, 1.0)
			var a: float = pow(1.0 - d, 2.0)
			img.set_pixel(x, y, Color(0, 0, 0, a * 0.8) if dark else Color(1, 1, 1, a))
	img.unlock()
	var t := ImageTexture.new()
	t.create_from_image(img)
	return t


static func additive(color: Color, tex: Texture = null, billboard := true) -> SpatialMaterial:
	var m := SpatialMaterial.new()
	m.flags_unshaded = true
	m.flags_transparent = true
	m.params_blend_mode = SpatialMaterial.BLEND_MODE_ADD
	m.albedo_color = color
	if tex != null:
		m.albedo_texture = tex
	if billboard:
		m.params_billboard_mode = SpatialMaterial.BILLBOARD_ENABLED
	m.params_cull_mode = SpatialMaterial.CULL_DISABLED
	return m


static func _expire(node: Node, seconds: float):
	var t := Timer.new()
	t.wait_time = seconds
	t.one_shot = true
	t.autostart = true
	node.add_child(t)
	t.connect("timeout", node, "queue_free")


# Muzzle flash quad (two-frame burst sprite) for a viewmodel; returns the node so the caller can toggle it.
static func make_flash(color: Color, size := 0.32) -> MeshInstance:
	var mi := MeshInstance.new()
	var q := QuadMesh.new()
	q.size = Vector2(size * 2.0, size)
	mi.mesh = q
	var m := additive(color, tex("burst"))
	mi.material_override = m
	mi.cast_shadow = GeometryInstance.SHADOW_CASTING_SETTING_OFF
	mi.visible = false
	return mi


static func sparks(world: Node, pos: Vector3, normal: Vector3, color: Color, amount := 18, scale := 1.0):
	if world == null or not world.is_inside_tree():
		return
	var root := Spatial.new()
	world.add_child(root)
	root.global_transform.origin = pos
	var p := CPUParticles.new()
	p.one_shot = true
	p.explosiveness = 0.95
	p.amount = amount
	p.lifetime = 0.45
	p.direction = normal if normal.length() > 0.1 else Vector3.UP
	p.spread = 70.0
	p.initial_velocity = 6.0 * scale
	p.initial_velocity_random = 0.6
	p.gravity = Vector3(0, -14, 0)
	p.scale_amount = 0.05 * scale
	p.scale_amount_random = 0.5
	var mesh := QuadMesh.new()
	mesh.size = Vector2(1, 1)
	p.mesh = mesh
	# Soft round sprite (radial gradient) so sparks read as glowing points, not squares.
	p.material_override = additive(color.lightened(0.3), tex("glow"))
	p.color = color
	p.emitting = true
	root.add_child(p)
	var flash := MeshInstance.new()
	var q := QuadMesh.new()
	q.size = Vector2(0.7, 0.35) * scale
	flash.mesh = q
	flash.material_override = additive(color, tex("burst"))
	root.add_child(flash)
	var l := OmniLight.new()
	l.light_color = color
	l.light_energy = 1.6 * scale
	l.omni_range = 2.6 * scale
	root.add_child(l)
	var t := Timer.new()
	t.wait_time = 0.06
	t.one_shot = true
	t.autostart = true
	root.add_child(t)
	t.connect("timeout", flash, "queue_free")
	t.connect("timeout", l, "queue_free")
	_expire(root, 0.7)


static func explosion(world: Node, pos: Vector3, radius: float, color: Color):
	sparks(world, pos, Vector3.UP, color, 40, max(1.5, radius * 0.6))
	if world == null or not world.is_inside_tree():
		return
	var ball := MeshInstance.new()
	var s := SphereMesh.new()
	s.radius = radius * 0.5
	s.height = radius
	s.radial_segments = 16
	s.rings = 8
	ball.mesh = s
	var m := additive(Color(color.r, color.g, color.b, 0.35), null, false)
	ball.material_override = m
	world.add_child(ball)
	ball.global_transform.origin = pos
	_expire(ball, 0.16)


# A scorch mark flat against the hit surface; the oldest marks are recycled.
static func scorch(world: Node, pos: Vector3, normal: Vector3):
	if world == null or not world.is_inside_tree() or normal.length() < 0.1:
		return
	var mi := MeshInstance.new()
	var q := QuadMesh.new()
	q.size = Vector2(0.45, 0.45)
	mi.mesh = q
	var m := SpatialMaterial.new()
	m.flags_transparent = true
	m.flags_unshaded = true
	m.albedo_texture = tex("scorch")
	m.albedo_color = Color(0, 0, 0, 0.75)
	mi.material_override = m
	mi.cast_shadow = GeometryInstance.SHADOW_CASTING_SETTING_OFF
	world.add_child(mi)
	var n := normal.normalized()
	var up := Vector3.UP if abs(n.dot(Vector3.UP)) < 0.95 else Vector3.FORWARD
	mi.global_transform = Transform(Basis(), pos + n * 0.02).looking_at(pos + n * 0.02 - n, up)
	var marks: Array = world.get_meta("nova_scorches") if world.has_meta("nova_scorches") else []
	marks.append(mi)
	world.set_meta("nova_scorches", marks)
	while marks.size() > MAX_SCORCH:
		var old = marks.pop_front()
		if old != null and is_instance_valid(old):
			old.queue_free()


# A thin glowing beam for hitscan shots (bots).
static func tracer(world: Node, from: Vector3, to: Vector3, color: Color):
	if world == null or not world.is_inside_tree():
		return
	var length := from.distance_to(to)
	if length < 0.2:
		return
	var mi := MeshInstance.new()
	var c := CylinderMesh.new()
	c.top_radius = 0.025
	c.bottom_radius = 0.025
	c.height = length
	c.radial_segments = 6
	c.rings = 1
	mi.mesh = c
	mi.material_override = additive(Color(color.r, color.g, color.b, 0.9), null, false)
	mi.cast_shadow = GeometryInstance.SHADOW_CASTING_SETTING_OFF
	world.add_child(mi)
	var mid := (from + to) * 0.5
	var dir := (to - from).normalized()
	var up := Vector3.UP if abs(dir.dot(Vector3.UP)) < 0.95 else Vector3.RIGHT
	var xf := Transform(Basis(), mid).looking_at(to, up)
	# CylinderMesh is Y-aligned; turn it onto the -Z look axis.
	xf.basis = xf.basis * Basis(Vector3.RIGHT, PI / 2.0)
	mi.global_transform = xf
	_expire(mi, 0.07)


# Godot 3 imports Ogg Vorbis with looping on: a one-shot player would never emit "finished" and never be freed.
static func one_shot(stream: AudioStream) -> AudioStream:
	if stream is AudioStreamOGGVorbis and stream.loop:
		stream.loop = false
	return stream


static func sound3d(world: Node, stream: AudioStream, pos: Vector3, db := 0.0, pitch := 1.0):
	if world == null or not world.is_inside_tree() or stream == null:
		return
	one_shot(stream)
	var p := AudioStreamPlayer3D.new()
	p.stream = stream
	p.unit_db = db
	p.pitch_scale = clamp(pitch, 0.4, 2.5)
	p.max_distance = 60.0
	world.add_child(p)
	p.global_transform.origin = pos
	p.play()
	p.connect("finished", p, "queue_free")
