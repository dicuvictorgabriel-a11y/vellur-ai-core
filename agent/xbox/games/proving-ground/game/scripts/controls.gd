extends Reference
# Input bindings (static helpers; main.gd calls install() at start), built in code so one table serves the Xbox controller (Windows.Gaming.Input through Godot's UWP joypad
# driver and its "__UWP_GAMEPAD__" mapping), a PC gamepad and the keyboard of the desktop preview.
#
#   Right trigger accelerate · Left trigger brake/reverse · Left stick steer · Right stick look around
#   A handbrake · B reset the truck · X hold to repair · Y headlights · RB camera · Menu pause · View diagnostics

const DEADZONE = 0.12

const ACTIONS = {
	"accelerate": {"keys": [KEY_W, KEY_UP], "axis": [JOY_ANALOG_R2, 1.0]},
	"brake": {"keys": [KEY_S, KEY_DOWN], "axis": [JOY_ANALOG_L2, 1.0]},
	"steer_left": {"keys": [KEY_A, KEY_LEFT], "axis": [JOY_AXIS_0, -1.0]},
	"steer_right": {"keys": [KEY_D, KEY_RIGHT], "axis": [JOY_AXIS_0, 1.0]},
	"look_left": {"keys": [KEY_J], "axis": [JOY_AXIS_2, -1.0]},
	"look_right": {"keys": [KEY_L], "axis": [JOY_AXIS_2, 1.0]},
	"look_up": {"keys": [KEY_I], "axis": [JOY_AXIS_3, -1.0]},
	"look_down": {"keys": [KEY_K], "axis": [JOY_AXIS_3, 1.0]},
	"handbrake": {"keys": [KEY_SPACE], "button": JOY_XBOX_A},
	"reset": {"keys": [KEY_R], "button": JOY_XBOX_B},
	"repair": {"keys": [KEY_F], "button": JOY_XBOX_X},
	"lights": {"keys": [KEY_H], "button": JOY_XBOX_Y},
	"camera": {"keys": [KEY_C], "button": JOY_R},
	"pause": {"keys": [KEY_ESCAPE, KEY_P], "button": JOY_START},
	"diagnostics": {"keys": [KEY_F3, KEY_TAB], "button": JOY_SELECT},
}


# Menu navigation uses Godot's built-in ui_* actions: D-pad moves, A (ui_accept) confirms, B (ui_cancel) goes back.
# install() makes sure those controller bindings exist. Menus must grab_focus() on a button when they open (hud.gd),
# otherwise the controller has nothing to move and the menu looks frozen on the console.
const UI_BUTTONS = {"ui_accept": JOY_XBOX_A, "ui_cancel": JOY_XBOX_B, "ui_up": JOY_DPAD_UP, "ui_down": JOY_DPAD_DOWN,
		"ui_left": JOY_DPAD_LEFT, "ui_right": JOY_DPAD_RIGHT}


static func install():
	for name in UI_BUTTONS:
		var b := InputEventJoypadButton.new()
		b.device = -1
		b.button_index = UI_BUTTONS[name]
		if not InputMap.action_has_event(name, b):
			InputMap.action_add_event(name, b)
	for name in ACTIONS:
		var spec = ACTIONS[name]
		if InputMap.has_action(name):
			InputMap.erase_action(name)
		InputMap.add_action(name, DEADZONE)
		for k in spec.get("keys", []):
			var e := InputEventKey.new()
			e.scancode = k
			InputMap.action_add_event(name, e)
		if spec.has("axis"):
			var m := InputEventJoypadMotion.new()
			m.device = -1
			m.axis = spec["axis"][0]
			m.axis_value = spec["axis"][1]
			InputMap.action_add_event(name, m)
		if spec.has("button"):
			var b := InputEventJoypadButton.new()
			b.device = -1
			b.button_index = spec["button"]
			InputMap.action_add_event(name, b)


static func steer() -> float:
	return Input.get_action_strength("steer_right") - Input.get_action_strength("steer_left")


static func look() -> Vector2:
	return Vector2(Input.get_action_strength("look_right") - Input.get_action_strength("look_left"),
			Input.get_action_strength("look_down") - Input.get_action_strength("look_up"))


static func pad_name() -> String:
	var pads := Input.get_connected_joypads()
	if pads.empty():
		return "no controller"
	return "%s (%s)" % [Input.get_joy_name(pads[0]), Input.get_joy_guid(pads[0])]


static func rumble(weak: float, strong: float, seconds: float):
	for p in Input.get_connected_joypads():
		Input.start_joy_vibration(p, clamp(weak, 0.0, 1.0), clamp(strong, 0.0, 1.0), seconds)
