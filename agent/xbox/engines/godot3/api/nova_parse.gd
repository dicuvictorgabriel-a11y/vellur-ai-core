extends SceneTree
# NOVA parse check (docs/GODOT-API.md): loads every script given on the command line with Godot 3.6's own parser, in
# one process, and prints the ones that fail. A parse error otherwise makes the headless tests hang until timeout.
func _init():
	var bad := []
	for p in OS.get_cmdline_args():
		if p.begins_with("res://") and p.ends_with(".gd"):
			var s = ResourceLoader.load(p, "", true)
			if s == null or not s.can_instance():
				bad.append(p)
	print("NOVA_PARSE_BAD ", to_json(bad))
	quit(1 if bad else 0)
