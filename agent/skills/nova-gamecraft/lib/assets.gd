extends Reference
# Helpers for imported glTF models in Godot 3.6. Reusable in any Godot 3 project that imports CC0 glTF packs:
# instance a model, adjust its PBR materials for Godot 3's forward renderer, find its AnimationPlayer, pick clips
# by suffix ("Run" matches "RobotArmature|Run"), loop locomotion clips and gather meshes for MultiMesh dressing.


static func instance(path: String) -> Spatial:
	var ps = load(path)
	if ps == null:
		push_error("missing model " + path)
		return Spatial.new()
	return ps.instance()


# glTF exports often say metallic = 1 with a metallic texture. Godot 3 has no reflection probes here, so fully
# metallic surfaces turn almost black. Lower the metallic factor once per shared material.
static func tame_materials(n: Node, metallic_scale := 0.35, min_roughness := 0.35, emission_boost := 0.0):
	if n is MeshInstance and n.mesh != null:
		for i in range(n.mesh.get_surface_count()):
			var m = n.mesh.surface_get_material(i)
			if m is SpatialMaterial and not m.has_meta("nova_tamed"):
				m.set_meta("nova_tamed", true)
				m.metallic = m.metallic * metallic_scale
				m.roughness = max(m.roughness, min_roughness)
				if emission_boost > 0.0:
					m.emission_enabled = true
					m.emission = m.albedo_color
					m.emission_energy = emission_boost
	for c in n.get_children():
		tame_materials(c, metallic_scale, min_roughness, emission_boost)


static func find_animation_player(n: Node):
	if n is AnimationPlayer:
		return n
	for c in n.get_children():
		var r = find_animation_player(c)
		if r != null:
			return r
	return null


static func clip(ap: AnimationPlayer, suffix: String) -> String:
	if ap == null:
		return ""
	for a in ap.get_animation_list():
		if a == suffix or a.ends_with("|" + suffix):
			return a
	return ""


static func loop_clips(ap: AnimationPlayer, suffixes: Array):
	for s in suffixes:
		var name := clip(ap, s)
		if name != "":
			ap.get_animation(name).loop = true


static func shadows(n: Node, on: bool):
	if n is GeometryInstance:
		n.cast_shadow = GeometryInstance.SHADOW_CASTING_SETTING_ON if on else GeometryInstance.SHADOW_CASTING_SETTING_OFF
	for c in n.get_children():
		shadows(c, on)


# Every MeshInstance of a model with its transform relative to the model root: [[Mesh, Transform], ...].
static func meshes(path: String) -> Array:
	var root := instance(path)
	tame_materials(root)
	var out := []
	_collect(root, Transform(), out)
	root.free()
	return out


static func _collect(n: Node, xf: Transform, out: Array):
	for c in n.get_children():
		if not c is Spatial:
			continue
		var cx: Transform = xf * c.transform
		if c is MeshInstance and c.mesh != null:
			out.append([c.mesh, cx])
		_collect(c, cx, out)


# One MultiMeshInstance per mesh of the model, drawing it at every transform in `placements`. Keeps the draw call
# count flat however many floor tiles or wall modules a map uses.
static func multimesh(parent: Node, path: String, placements: Array, cast_shadows := true) -> int:
	if placements.empty():
		return 0
	var parts := meshes(path)
	for part in parts:
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = part[0]
		mm.instance_count = placements.size()
		for i in range(placements.size()):
			mm.set_instance_transform(i, placements[i] * part[1])
		var mmi := MultiMeshInstance.new()
		mmi.multimesh = mm
		mmi.cast_shadow = GeometryInstance.SHADOW_CASTING_SETTING_ON if cast_shadows else GeometryInstance.SHADOW_CASTING_SETTING_OFF
		mmi.name = path.get_file().get_basename()
		parent.add_child(mmi)
	return parts.size()
