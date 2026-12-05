extends Reference
# Save data in the app's own storage (user:// is the package's LocalState folder on Xbox). One small JSON file.

const PATH = "user://proving_ground_save.json"

var data := {"version": 1, "sessions": 0, "best_speed_kmh": 0.0, "impacts": 0, "repairs": 0, "distance_km": 0.0}
var last_error := ""
var saved_at := 0


func load_data() -> bool:
	var f := File.new()
	if not f.file_exists(PATH):
		return false
	if f.open(PATH, File.READ) != OK:
		last_error = "cannot open save file"
		return false
	var parsed := JSON.parse(f.get_as_text())
	f.close()
	if parsed.error != OK or typeof(parsed.result) != TYPE_DICTIONARY:
		last_error = "save file is damaged; starting fresh"
		return false
	for k in parsed.result:
		data[k] = parsed.result[k]
	return true


func save() -> bool:
	var f := File.new()
	if f.open(PATH, File.WRITE) != OK:
		last_error = "cannot write save file"
		return false
	f.store_string(JSON.print(data, " "))
	f.close()
	saved_at = OS.get_ticks_msec()
	last_error = ""
	return true
