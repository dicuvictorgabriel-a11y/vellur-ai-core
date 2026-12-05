extends Reference
# Ground navigation for bots on a uniform grid using Godot's built-in AStar2D.
# Godot 3.x bakes navigation meshes only in the editor (the recast module is not in export templates), so maps that
# are built at runtime (built-in or JSON) get a grid instead. A cell is blocked when a box's footprint, grown by the
# agent radius, overlaps it and the box sits between step height and head height.

var cell := 1.0
var origin := Vector2.ZERO
var cols := 0
var rows := 0
var astar := AStar2D.new()
var open_cells := 0


func build(half_extent: Vector2, boxes: Array, agent_radius := 0.6, step := 0.45, head := 1.9) -> int:
	astar.clear()
	origin = -half_extent
	cols = int(ceil(half_extent.x * 2.0 / cell))
	rows = int(ceil(half_extent.y * 2.0 / cell))
	open_cells = 0
	for r in range(rows):
		for c in range(cols):
			var p := _center(c, r)
			if _blocked(p, boxes, agent_radius, step, head):
				continue
			astar.add_point(_id(c, r), p)
			open_cells += 1
	for r in range(rows):
		for c in range(cols):
			var id := _id(c, r)
			if not astar.has_point(id):
				continue
			for d in [Vector2(1, 0), Vector2(0, 1), Vector2(1, 1), Vector2(-1, 1)]:
				var nc := c + int(d.x)
				var nr := r + int(d.y)
				if nc < 0 or nr < 0 or nc >= cols or nr >= rows or not astar.has_point(_id(nc, nr)):
					continue
				if d.x != 0 and d.y != 0:
					# No diagonal corner cutting.
					if not astar.has_point(_id(c + int(d.x), r)) or not astar.has_point(_id(c, nr)):
						continue
				astar.connect_points(id, _id(nc, nr))
	return open_cells


func _id(c: int, r: int) -> int:
	return r * cols + c


func _center(c: int, r: int) -> Vector2:
	return origin + Vector2((c + 0.5) * cell, (r + 0.5) * cell)


func _blocked(p: Vector2, boxes: Array, radius: float, step: float, head: float) -> bool:
	for b in boxes:
		var pos: Vector3 = b["pos"]
		var size: Vector3 = b["size"]
		var bottom := pos.y - size.y * 0.5
		var top := pos.y + size.y * 0.5
		if top <= step or bottom >= head:
			continue
		if abs(p.x - pos.x) < size.x * 0.5 + radius and abs(p.y - pos.z) < size.z * 0.5 + radius:
			return true
	if p.x < origin.x + radius or p.y < origin.y + radius or p.x > -origin.x - radius or p.y > -origin.y - radius:
		return true
	return false


func is_open(world: Vector3) -> bool:
	var c := int(floor((world.x - origin.x) / cell))
	var r := int(floor((world.z - origin.y) / cell))
	return c >= 0 and r >= 0 and c < cols and r < rows and astar.has_point(_id(c, r))


func path(from: Vector3, to: Vector3) -> PoolVector3Array:
	var out := PoolVector3Array()
	if open_cells == 0:
		return out
	var a := astar.get_closest_point(Vector2(from.x, from.z))
	var b := astar.get_closest_point(Vector2(to.x, to.z))
	if a < 0 or b < 0:
		return out
	for p in astar.get_point_path(a, b):
		out.append(Vector3(p.x, from.y, p.y))
	if out.size() > 0:
		out.append(Vector3(to.x, from.y, to.z))
	return out
