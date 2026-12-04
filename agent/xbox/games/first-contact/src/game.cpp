// NOVA — FIRST CONTACT: a small first-person exploration game, the native Xbox infrastructure proof (docs/XBOX.md).
// Retrofuturistic plaza at dusk: chrome pillars, floating mirror spheres, an endless reflective grid, three beacons.
// Walk with the left stick, look with the right stick, press A near a beacon to bring it online, Menu pauses.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

#include "nova/kit.h"

namespace {

using nova::Vec3;

constexpr float kHalfArena = 14.0f;    // the plaza is 28 × 28 m
constexpr float kEye = 1.65f;
constexpr float kRadius = 0.35f;       // player collision radius
constexpr float kWalk = 4.2f, kRun = 7.0f;
constexpr float kTurn = 2.6f, kPitchRate = 1.9f;
constexpr float kReach = 2.6f;         // how close to a beacon A works

struct Solid { Vec3 c, h; };          // axis-aligned collision box (centre, half extents)

struct Beacon {
  Vec3 pos;
  Vec3 color;
  bool online = false;
  float pulse = 0;
};

const uint32_t kWhite = 0xF2EEE6FF, kAccent = 0xFF7AB8FF, kCyan = 0x6FE6FFFF, kDim = 0xB8B2C8FF;

class FirstContact : public nova::Game {
 public:
  const char* title() const override { return "NOVA - FIRST CONTACT"; }

  void start(nova::Frame& f) override {
    f.sky_top = {0.04f, 0.02f, 0.11f};
    f.sky_horizon = {0.95f, 0.38f, 0.42f};
    f.sun_dir = {-0.35f, 0.18f, 0.92f};      // low sun behind the far wall
    f.sun_color = {1.0f, 0.62f, 0.42f};
    f.ambient = {0.10f, 0.08f, 0.16f};
    f.fog_density = 0.018f;
    pos_ = {0, 0, -9};
    yaw_ = 0;
    pitch_ = 0;
    build_level();
  }

  void update(const nova::Input& in, const nova::Stats& st, nova::Frame& f) override {
    time_ += in.dt;
    if (in.pressed(nova::Menu)) toggle_pause();
    if (in.pressed(nova::View)) show_stats_ = !show_stats_;
    if (paused_) menu(in, f); else play(in, f);
    draw_world(f);
    draw_hud(in, st, f);
    if (paused_) draw_menu(f);
  }

 private:
  Vec3 pos_;
  float yaw_ = 0, pitch_ = 0, bob_ = 0, time_ = 0;
  bool paused_ = false, show_stats_ = true, invert_ = false, vibration_ = true;
  int menu_index_ = 0, online_ = 0;
  float rumble_timer_ = 0, message_timer_ = 0;
  std::string message_;
  std::vector<Solid> solids_;
  std::vector<nova::Primitive> scenery_;
  std::vector<Beacon> beacons_;
  std::vector<Vec3> orbs_;

  // ── level ─────────────────────────────────────────────────────────────────────────────
  void solid(Vec3 c, Vec3 h, nova::Material m) {
    solids_.push_back({c, h});
    nova::Primitive p;
    p.center = c;
    p.half = h;
    p.material = m;
    scenery_.push_back(p);
  }

  void build_level() {
    nova::Material floor{{0.10f, 0.08f, 0.16f}, 0.55f, 0.0f, 1.0f};
    nova::Material chrome{{0.85f, 0.88f, 0.95f}, 0.95f, 0.0f, 0.0f};
    nova::Material wall{{0.20f, 0.14f, 0.32f}, 0.35f, 0.0f, 0.6f};
    nova::Material neon{{1.0f, 0.35f, 0.75f}, 0.0f, 1.6f, 0.0f};
    nova::Material neon_cyan{{0.30f, 0.90f, 1.0f}, 0.0f, 1.6f, 0.0f};

    nova::Primitive ground;
    ground.center = {0, -0.5f, 0};
    ground.half = {kHalfArena + 6, 0.5f, kHalfArena + 6};
    ground.material = floor;
    scenery_.push_back(ground);

    const float t = 0.5f, hh = 1.4f;   // boundary walls: 1 m thick, 2.8 m high
    solid({0, hh, kHalfArena + t}, {kHalfArena + 1, hh, t}, wall);
    solid({0, hh, -kHalfArena - t}, {kHalfArena + 1, hh, t}, wall);
    solid({kHalfArena + t, hh, 0}, {t, hh, kHalfArena + 1}, wall);
    solid({-kHalfArena - t, hh, 0}, {t, hh, kHalfArena + 1}, wall);
    // neon strips along the top of the walls (visual only)
    for (int s = -1; s <= 1; s += 2) {
      nova::Primitive strip;
      strip.center = {0, 2.85f, s * (kHalfArena + 0.02f)};
      strip.half = {kHalfArena, 0.04f, 0.04f};
      strip.material = s < 0 ? neon : neon_cyan;
      scenery_.push_back(strip);
      strip.center = {s * (kHalfArena + 0.02f), 2.85f, 0};
      strip.half = {0.04f, 0.04f, kHalfArena};
      scenery_.push_back(strip);
    }
    // chrome pillars in two rings
    const float ring[8][2] = {{-6, -3}, {6, -3}, {-6, 5}, {6, 5}, {-10, 10}, {10, 10}, {-10, -9}, {10, -9}};
    for (auto& r : ring) solid({r[0], 2.0f, r[1]}, {0.6f, 2.0f, 0.6f}, chrome);
    // low monolith in the centre
    solid({0, 0.6f, 2.0f}, {1.6f, 0.6f, 0.4f}, wall);

    beacons_ = {{{0, 1.1f, -4.5f}, {1.0f, 0.45f, 0.8f}},
                {{-9.5f, 1.1f, 2.0f}, {0.35f, 0.95f, 1.0f}},
                {{9.0f, 1.1f, 9.0f}, {1.0f, 0.82f, 0.35f}}};
    for (const Beacon& b : beacons_) solids_.push_back({{b.pos.x, 0.5f, b.pos.z}, {0.45f, 0.5f, 0.45f}});   // pedestal
    orbs_ = {{-3, 3.2f, 8}, {3.5f, 4.0f, 9}, {0, 5.0f, 12}, {-11, 3.6f, -3}, {11, 3.8f, 0}};
  }

  // ── gameplay ──────────────────────────────────────────────────────────────────────────
  void toggle_pause() {
    paused_ = !paused_;
    menu_index_ = 0;
  }

  void play(const nova::Input& in, nova::Frame& f) {
    float look_y = invert_ ? -in.pad.ry : in.pad.ry;
    yaw_ += in.pad.rx * kTurn * in.dt;
    pitch_ = std::clamp(pitch_ + look_y * kPitchRate * in.dt, -1.3f, 1.3f);

    float speed = (in.down(nova::LeftStick) || in.pad.lt > 0.5f) ? kRun : kWalk;
    Vec3 fwd{std::sin(yaw_), 0, std::cos(yaw_)}, right{std::cos(yaw_), 0, -std::sin(yaw_)};
    Vec3 move = fwd * in.pad.ly + right * in.pad.lx;
    float len = nova::length(move);
    if (len > 1) move = move * (1 / len);
    Vec3 step = move * (speed * in.dt);
    // move one axis at a time so the player slides along walls
    pos_.x += step.x;
    collide();
    pos_.z += step.z;
    collide();
    bob_ += len * speed * in.dt * 1.8f;

    int near = nearest_beacon();
    if (near >= 0 && in.pressed(nova::A) && !beacons_[near].online) {
      beacons_[near].online = true;
      ++online_;
      rumble_timer_ = 0.35f;
      char buf[64];
      std::snprintf(buf, sizeof buf, "BEACON %d/3 ONLINE", online_);
      message_ = online_ == 3 ? "FIRST CONTACT ESTABLISHED" : buf;
      message_timer_ = online_ == 3 ? 1e9f : 2.5f;
      nova::log("beacon %d online (%d/3)", near, online_);
    }
    if (rumble_timer_ > 0) {
      rumble_timer_ -= in.dt;
      if (vibration_) { f.rumble_low = 0.6f; f.rumble_high = 0.9f; }
    }
    if (message_timer_ > 0) message_timer_ -= in.dt;
  }

  void collide() {
    for (const Solid& s : solids_) {
      float cx = std::clamp(pos_.x, s.c.x - s.h.x, s.c.x + s.h.x);
      float cz = std::clamp(pos_.z, s.c.z - s.h.z, s.c.z + s.h.z);
      float dx = pos_.x - cx, dz = pos_.z - cz, d2 = dx * dx + dz * dz;
      if (d2 >= kRadius * kRadius) continue;
      if (d2 > 1e-8f) {
        float d = std::sqrt(d2), push = kRadius - d;
        pos_.x += dx / d * push;
        pos_.z += dz / d * push;
      } else {   // centre inside the box: push out along the shallowest axis
        float px = s.h.x - std::fabs(pos_.x - s.c.x) + kRadius, pz = s.h.z - std::fabs(pos_.z - s.c.z) + kRadius;
        if (px < pz) pos_.x += (pos_.x < s.c.x ? -px : px); else pos_.z += (pos_.z < s.c.z ? -pz : pz);
      }
    }
  }

  int nearest_beacon() const {
    int best = -1;
    float best_d = kReach;
    for (size_t i = 0; i < beacons_.size(); ++i) {
      float dx = beacons_[i].pos.x - pos_.x, dz = beacons_[i].pos.z - pos_.z, d = std::sqrt(dx * dx + dz * dz);
      if (d < best_d) { best_d = d; best = (int)i; }
    }
    return best;
  }

  void menu(const nova::Input& in, nova::Frame& f) {
    const int items = 5;
    bool up = in.pressed(nova::DPadUp) || (in.pad.ly > 0.6f && in.prev.ly <= 0.6f);
    bool down = in.pressed(nova::DPadDown) || (in.pad.ly < -0.6f && in.prev.ly >= -0.6f);
    if (up) menu_index_ = (menu_index_ + items - 1) % items;
    if (down) menu_index_ = (menu_index_ + 1) % items;
    if (in.pressed(nova::B)) { paused_ = false; return; }
    if (!in.pressed(nova::A)) return;
    switch (menu_index_) {
      case 0: paused_ = false; break;
      case 1: show_stats_ = !show_stats_; break;
      case 2: invert_ = !invert_; break;
      case 3: vibration_ = !vibration_; if (vibration_) rumble_timer_ = 0.2f; break;
      case 4: f.quit = true; break;
    }
  }

  // ── drawing ───────────────────────────────────────────────────────────────────────────
  void draw_world(nova::Frame& f) {
    f.camera.pos = {pos_.x, kEye + std::sin(bob_) * 0.035f, pos_.z};
    f.camera.yaw = yaw_;
    f.camera.pitch = pitch_;
    f.primitives.insert(f.primitives.end(), scenery_.begin(), scenery_.end());
    for (size_t i = 0; i < orbs_.size(); ++i) {
      nova::Primitive o;
      o.shape = nova::Shape::Sphere;
      float r = 0.9f + 0.25f * (float)(i % 3);
      o.center = orbs_[i] + Vec3{0, std::sin(time_ * 0.7f + (float)i) * 0.35f, 0};
      o.half = {r, r, r};
      o.material = {{0.9f, 0.92f, 1.0f}, 1.0f, 0.0f, 0.0f};
      f.primitives.push_back(o);
    }
    for (Beacon& b : beacons_) {
      nova::Primitive ped;
      ped.center = {b.pos.x, 0.5f, b.pos.z};
      ped.half = {0.45f, 0.5f, 0.45f};
      ped.material = {{0.25f, 0.2f, 0.35f}, 0.6f, 0.0f, 0.5f};
      f.primitives.push_back(ped);
      nova::Primitive core;
      core.shape = nova::Shape::Sphere;
      float s = b.online ? 0.42f + 0.05f * std::sin(time_ * 4) : 0.36f;
      core.center = {b.pos.x, b.pos.y + 0.25f + std::sin(time_ * 1.5f + b.pos.x) * 0.08f, b.pos.z};
      core.half = {s, s, s};
      core.material = b.online ? nova::Material{b.color, 0.2f, 1.8f, 0.0f} : nova::Material{{0.5f, 0.5f, 0.55f}, 0.9f, 0.0f, 0.0f};
      f.primitives.push_back(core);
      nova::Primitive ringp;
      ringp.center = {b.pos.x, 0.03f, b.pos.z};
      ringp.half = {1.0f, 0.02f, 1.0f};
      ringp.yaw = time_ * (b.online ? 1.2f : 0.2f);
      ringp.material = {b.color, 0.0f, b.online ? 1.2f : 0.25f, 0.0f};
      f.primitives.push_back(ringp);
      if (b.online && f.lights.size() < 4) f.lights.push_back({core.center, b.color * 2.2f, 9.0f});
    }
  }

  void text(nova::Frame& f, float x, float y, float scale, uint32_t rgba, const std::string& s) {
    f.texts.push_back({x, y, scale, rgba, s});
  }
  void centered(nova::Frame& f, float y, float scale, uint32_t rgba, const std::string& s) {
    text(f, 960 - nova::text_width(s, scale) / 2, y, scale, rgba, s);
  }

  void draw_hud(const nova::Input& in, const nova::Stats& st, nova::Frame& f) {
    // title-safe area: 5% inset from every TV edge
    const float L = 96, T = 54;
    char buf[160];
    std::snprintf(buf, sizeof buf, "%.0f FPS  %.1f MS", st.fps, st.frame_ms);
    f.rects.push_back({L - 12, T - 10, 330, 46, 0x0A0614B0});
    text(f, L, T, 3.0f, st.fps >= 55 || st.fps == 0 ? kCyan : kAccent, buf);
    if (show_stats_) {
      f.rects.push_back({L - 12, T + 44, 560, 170, 0x0A0614A0});
      std::snprintf(buf, sizeof buf, "CPU %.2f MS  DRAWS %u", st.cpu_ms, st.draws);
      text(f, L, T + 56, 2.0f, kDim, buf);
      std::snprintf(buf, sizeof buf, "%ux%u  %s", st.width, st.height, st.platform.c_str());
      text(f, L, T + 82, 2.0f, kDim, buf);
      text(f, L, T + 108, 2.0f, kDim, "GPU " + st.adapter.substr(0, 28));
      std::snprintf(buf, sizeof buf, "POS %.1f %.1f  BEACONS %d/3", pos_.x, pos_.z, online_);
      text(f, L, T + 134, 2.0f, kDim, buf);
      text(f, L, T + 160, 2.0f, in.pad.connected ? kCyan : kAccent, in.pad.connected ? "CONTROLLER CONNECTED" : "NO CONTROLLER");
    }
    // crosshair
    f.rects.push_back({957, 530, 6, 20, 0xFFFFFFB0});
    f.rects.push_back({950, 537, 20, 6, 0xFFFFFFB0});

    if (!in.pad.connected) centered(f, 700, 4.0f, kAccent, "CONNECT A CONTROLLER");
    int near = nearest_beacon();
    if (!paused_ && near >= 0 && !beacons_[near].online) centered(f, 760, 3.0f, kWhite, "PRESS A TO ACTIVATE THE BEACON");
    if (message_timer_ > 0) centered(f, 220, 5.0f, online_ == 3 ? kCyan : kAccent, message_);
    text(f, L, 1080 - T - 24, 2.0f, kDim, "MENU  PAUSE     VIEW  DIAGNOSTICS");
  }

  void draw_menu(nova::Frame& f) {
    f.rects.push_back({0, 0, 1920, 1080, 0x05030ACC});
    f.rects.push_back({660, 300, 600, 480, 0x1A1230F0});
    f.rects.push_back({660, 300, 600, 6, kAccent});
    centered(f, 340, 6.0f, kWhite, "PAUSED");
    const std::string items[5] = {"RESUME", std::string("PERFORMANCE: ") + (show_stats_ ? "ON" : "OFF"),
                                  std::string("INVERT LOOK: ") + (invert_ ? "ON" : "OFF"),
                                  std::string("VIBRATION: ") + (vibration_ ? "ON" : "OFF"), "QUIT GAME"};
    for (int i = 0; i < 5; ++i) {
      float y = 440 + i * 56.0f;
      if (i == menu_index_) f.rects.push_back({700, y - 12, 520, 48, 0xFF7AB840});
      centered(f, y, 3.0f, i == menu_index_ ? kWhite : kDim, (i == menu_index_ ? "> " : "  ") + items[i]);
    }
    centered(f, 730, 2.0f, kDim, "A SELECT   B RESUME   D-PAD MOVE");
  }
};

}  // namespace

nova::Game* nova::create_game() { return new FirstContact(); }
