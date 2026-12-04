// NOVA Xbox Kit — the platform-independent game interface (docs/XBOX.md).
//
// A game implements nova::Game and describes each frame as data (camera, lit primitives, lights, text). The kit
// supplies the platform: on Xbox (UWP Developer Mode) a CoreApplication window, Direct3D 11, Windows.Gaming.Input
// controllers and vibration (src/uwp_main.cpp, src/renderer_d3d11.cpp); on Linux a headless host for NOVA's
// deterministic gameplay tests (src/headless.cpp). The kit is a thin adapter over official OS APIs, not an engine.
#pragma once
#include <cmath>
#include <cstdint>
#include <string>
#include <vector>

namespace nova {

struct Vec3 {
  float x = 0, y = 0, z = 0;
};
inline Vec3 operator+(Vec3 a, Vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline Vec3 operator-(Vec3 a, Vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline Vec3 operator*(Vec3 a, float s) { return {a.x * s, a.y * s, a.z * s}; }
inline float dot(Vec3 a, Vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline float length(Vec3 a) { return std::sqrt(dot(a, a)); }

// Controller buttons (bit values match Windows.Gaming.Input.GamepadButtons).
enum Button : uint32_t {
  Menu = 0x1, View = 0x2, A = 0x4, B = 0x8, X = 0x10, Y = 0x20,
  DPadUp = 0x40, DPadDown = 0x80, DPadLeft = 0x100, DPadRight = 0x200,
  LeftShoulder = 0x400, RightShoulder = 0x800, LeftStick = 0x1000, RightStick = 0x2000,
};

struct Pad {
  bool connected = false;
  float lx = 0, ly = 0, rx = 0, ry = 0;  // sticks, -1..1, dead zone already applied (up is +y)
  float lt = 0, rt = 0;                  // triggers, 0..1
  uint32_t buttons = 0;
};

struct Input {
  Pad pad, prev;
  float dt = 0;        // seconds since the previous frame (clamped to 0.1)
  double time = 0;     // seconds since start
  bool down(uint32_t b) const { return (pad.buttons & b) != 0; }
  bool pressed(uint32_t b) const { return (pad.buttons & b) && !(prev.buttons & b); }
};

struct Material {
  Vec3 color{0.8f, 0.8f, 0.8f};
  float metallic = 0;   // 0 = matte, 1 = chrome (reflects the sky and the floor grid)
  float emissive = 0;   // self-lit glow
  float grid = 0;       // 0..1 strength of the retro world-space grid lines
};

enum class Shape : uint8_t { Box, Sphere };

struct Primitive {
  Shape shape = Shape::Box;
  Vec3 center;
  Vec3 half{0.5f, 0.5f, 0.5f};  // half extents (sphere: radius per axis)
  float yaw = 0;                // rotation around +y, radians
  Material material;
};

struct PointLight {
  Vec3 pos;
  Vec3 color{1, 1, 1};
  float range = 8;
};

struct Camera {
  Vec3 pos;
  float yaw = 0, pitch = 0;     // radians; yaw 0 looks down +z
  float fov_y = 1.05f;          // radians
};

// 2D overlay in a virtual 1920×1080 space (scaled to the real back buffer, safe for TVs).
struct Rect { float x, y, w, h; uint32_t rgba; };
struct Text { float x, y, scale; uint32_t rgba; std::string s; };

struct Frame {
  Camera camera;
  Vec3 sky_top{0.05f, 0.02f, 0.12f}, sky_horizon{0.9f, 0.35f, 0.45f};
  Vec3 sun_dir{-0.4f, 0.8f, 0.3f}, sun_color{1.0f, 0.85f, 0.7f};
  Vec3 ambient{0.12f, 0.1f, 0.18f};
  float fog_density = 0.02f;
  std::vector<Primitive> primitives;
  std::vector<PointLight> lights;   // first 4 are used
  std::vector<Rect> rects;
  std::vector<Text> texts;
  float rumble_low = 0, rumble_high = 0;  // controller vibration 0..1 (cleared each frame)
  bool quit = false;                      // the game asks to exit
  void clear_dynamic() { primitives.clear(); lights.clear(); rects.clear(); texts.clear(); rumble_low = rumble_high = 0; }
};

struct Stats {
  float fps = 0, frame_ms = 0, cpu_ms = 0;
  uint32_t width = 0, height = 0, draws = 0;
  std::string adapter;   // GPU description, or "headless"
  std::string platform;  // "Xbox (UWP)", "Windows (UWP)", "headless"
};

class Game {
 public:
  virtual ~Game() = default;
  virtual const char* title() const = 0;
  virtual void start(Frame& frame) = 0;
  virtual void update(const Input& in, const Stats& stats, Frame& frame) = 0;
};

Game* create_game();   // implemented once by each game
void log(const char* fmt, ...);   // to LocalState\nova.log on Xbox, stderr when headless

// Text width in virtual pixels (overlay font: 5×7 glyphs on an 8×8 cell, uppercase).
inline float text_width(const std::string& s, float scale) { return s.size() * 8.0f * scale; }

}  // namespace nova
