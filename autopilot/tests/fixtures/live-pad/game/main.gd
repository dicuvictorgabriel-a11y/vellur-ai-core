extends Node2D
# Reports what Godot itself reads from joypad 0 (axes, analog triggers, every button), moves a square with the left
# stick and plays a quiet tone while A is held, so video, audio and input can all be observed from the page.

const AXES := {"lx": JOY_ANALOG_LX, "ly": JOY_ANALOG_LY, "rx": JOY_ANALOG_RX, "ry": JOY_ANALOG_RY,
		"lt": JOY_ANALOG_L2, "rt": JOY_ANALOG_R2}
const BUTTONS := {"A": JOY_XBOX_A, "B": JOY_XBOX_B, "X": JOY_XBOX_X, "Y": JOY_XBOX_Y, "LB": JOY_L, "RB": JOY_R,
		"LT": JOY_L2, "RT": JOY_R2, "LS": JOY_L3, "RS": JOY_R3, "View": JOY_SELECT, "Menu": JOY_START,
		"Up": JOY_DPAD_UP, "Down": JOY_DPAD_DOWN, "Left": JOY_DPAD_LEFT, "Right": JOY_DPAD_RIGHT}

var pos := Vector2(480, 270)
var presses := {}
var _gen: AudioStreamGeneratorPlayback
var _phase := 0.0


func _ready():
	add_to_group("player")
	var p := AudioStreamPlayer.new()
	var g := AudioStreamGenerator.new()
	g.mix_rate = 22050
	p.stream = g
	p.volume_db = -18.0
	add_child(p)
	p.play()
	_gen = p.get_stream_playback()


func _process(delta):
	var v := Vector2(Input.get_joy_axis(0, JOY_ANALOG_LX), Input.get_joy_axis(0, JOY_ANALOG_LY))
	if v.length() > 0.15:
		pos += v * 300.0 * delta
	pos.x = clamp(pos.x, 0, 960)
	pos.y = clamp(pos.y, 0, 540)
	for k in BUTTONS:
		if Input.is_joy_button_pressed(0, BUTTONS[k]) and not presses.get(k + "_down", false):
			presses[k] = presses.get(k, 0) + 1
		presses[k + "_down"] = Input.is_joy_button_pressed(0, BUTTONS[k])
	if _gen:
		var on := Input.is_joy_button_pressed(0, JOY_XBOX_A)
		for _i in range(_gen.get_frames_available()):
			_phase = fmod(_phase + 440.0 / 22050.0, 1.0)
			var s := sin(_phase * TAU) * (0.3 if on else 0.0)
			_gen.push_frame(Vector2(s, s))
	update()


func _draw():
	var lt := Input.get_joy_axis(0, JOY_ANALOG_L2)
	var col := Color(0.2 + 0.8 * lt, 0.8, 1.0 - 0.8 * lt)
	draw_rect(Rect2(pos - Vector2(30, 30), Vector2(60, 60)), col)


func nova_state() -> Dictionary:
	var axes := {}
	for k in AXES:
		axes[k] = stepify(Input.get_joy_axis(0, AXES[k]), 0.01)
	var down := []
	var counts := {}
	for k in BUTTONS:
		if Input.is_joy_button_pressed(0, BUTTONS[k]):
			down.append(k)
		counts[k] = presses.get(k, 0)
	return {"position": [stepify(pos.x, 0.1), stepify(pos.y, 0.1), 0.0], "axes": axes, "down": down, "presses": counts,
			"pads": Input.get_connected_joypads().size(), "pad_name": Input.get_joy_name(0) if Input.get_connected_joypads().size() else ""}
