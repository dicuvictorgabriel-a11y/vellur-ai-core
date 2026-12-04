// Deterministic gameplay tests for FIRST CONTACT, run headless on the Linux build host (`nova-xbox test`).
// They exercise the same game code that ships in the Xbox package with scripted controller input. They prove
// game logic only: never rendering, performance or behaviour on the physical console.
#include <cmath>
#include <cstdio>
#include <string>

#include "nova/sim.h"

static int failures = 0, checks = 0;
#define CHECK(cond, msg)                                         \
  do {                                                           \
    ++checks;                                                    \
    if (!(cond)) { ++failures; std::printf("FAIL %s\n", msg); } \
    else std::printf("ok   %s\n", msg);                          \
  } while (0)

static nova::Pad stick(float lx, float ly, float rx = 0, float ry = 0) {
  nova::Pad p;
  p.lx = lx; p.ly = ly; p.rx = rx; p.ry = ry;
  return p;
}

static int lights(const nova::Frame& f) { return (int)f.lights.size(); }

// Walks (camera yaw 0) towards (x, z) until within 0.2 m or blocked; returns the frames used.
static int walk_to(nova::Sim& s, float x, float z, int max_frames = 1200) {
  int n = 0;
  for (; n < max_frames; ++n) {
    const nova::Vec3 p = s.frame().camera.pos;
    float dx = x - p.x, dz = z - p.z, d = std::sqrt(dx * dx + dz * dz);
    if (d < 0.2f) break;
    float k = d > 1 ? 1 / d : 1;
    s.step(stick(dx * k, dz * k), 1);
  }
  return n;
}

int main() {
  {
    nova::Sim s;
    s.idle();
    float z0 = s.frame().camera.pos.z;
    s.step(stick(0, 1), 30);
    CHECK(s.frame().camera.pos.z > z0 + 1.5f, "left stick forward walks forward (+z at yaw 0)");
    float x0 = s.frame().camera.pos.x;
    s.step(stick(1, 0), 20);
    CHECK(s.frame().camera.pos.x > x0 + 0.8f, "left stick right strafes right");
  }
  {
    nova::Sim s;
    s.idle();
    float yaw0 = s.frame().camera.yaw, pitch0 = s.frame().camera.pitch;
    s.step(stick(0, 0, 1, 0), 30);
    CHECK(s.frame().camera.yaw > yaw0 + 0.5f, "right stick turns the camera");
    s.step(stick(0, 0, 0, 1), 30);
    CHECK(s.frame().camera.pitch > pitch0 + 0.3f, "right stick up looks up");
    s.step(stick(0, 0, 0, 1), 600);
    CHECK(s.frame().camera.pitch <= 1.3f + 1e-4f, "looking up is clamped");
  }
  {
    nova::Sim s;   // walk into the south wall for 20 s: the player must stay inside the plaza
    s.step(stick(0, 0, 1, 0), 72);   // turn ~180°
    s.step(stick(0, 1), 1200);
    float z = s.frame().camera.pos.z;
    CHECK(z > -14.0f + 0.3f, "boundary wall blocks the player");
  }
  {
    nova::Sim s;   // spawn (0,-9) looking +z; the first beacon pedestal is at (0,-4.5): walking straight hits it
    s.step(stick(0, 1), 600);
    float z = s.frame().camera.pos.z;
    CHECK(z < -4.5f - 0.45f, "beacon pedestal is solid");
    CHECK(s.shows("PRESS A TO ACTIVATE"), "activation prompt appears next to the beacon");
    int before = lights(s.frame());
    s.tap(nova::A);
    CHECK(s.shows("BEACON 1/3 ONLINE"), "A activates the beacon and announces it");
    CHECK(lights(s.frame()) == before + 1, "an activated beacon adds a point light");
    CHECK(!s.shows("PRESS A TO ACTIVATE"), "prompt disappears once the beacon is online");
  }
  {
    nova::Sim s;   // vibration pulses on activation and can be switched off in the pause menu
    s.step(stick(0, 1), 600);
    nova::Pad a; a.buttons = nova::A;
    const nova::Frame& f = s.step(a, 1);
    CHECK(f.rumble_low > 0 && f.rumble_high > 0, "activation pulses the controller vibration");
    s.idle(60);
    CHECK(s.frame().rumble_low == 0, "vibration stops after the pulse");
  }
  {
    nova::Sim s;   // pause menu: freezes the world, navigable with the D-pad, toggles settings, quits
    s.idle();
    s.tap(nova::Menu);
    CHECK(s.shows("PAUSED") && s.shows("RESUME"), "Menu opens the pause menu");
    float z0 = s.frame().camera.pos.z;
    s.step(stick(0, 1), 60);
    CHECK(std::fabs(s.frame().camera.pos.z - z0) < 1e-4f, "the world is frozen while paused");
    CHECK(s.shows("> QUIT GAME"), "the left stick also moves the selection (up wraps to QUIT)");
    s.tap(nova::Menu); s.tap(nova::Menu);   // reopening resets the selection
    CHECK(s.shows("> RESUME"), "reopening the menu selects RESUME");
    s.tap(nova::DPadDown);
    CHECK(s.shows("> PERFORMANCE: ON"), "D-pad moves the selection");
    s.tap(nova::A);
    CHECK(s.shows("PERFORMANCE: OFF"), "A toggles the selected setting");
    CHECK(!s.shows("CPU "), "performance panel hides when switched off");
    s.tap(nova::B);
    CHECK(!s.shows("PAUSED"), "B resumes");
    s.tap(nova::View);
    CHECK(s.shows("CPU "), "View brings the diagnostics back");
    s.tap(nova::Menu);
    for (int i = 0; i < 4; ++i) s.tap(nova::DPadDown);
    CHECK(s.shows("> QUIT GAME"), "QUIT is reachable with the D-pad");
    s.tap(nova::DPadDown);
    CHECK(s.shows("> RESUME"), "selection wraps around");
    s.tap(nova::DPadUp);
    nova::Pad a; a.buttons = nova::A;
    CHECK(s.step(a, 1).quit, "QUIT GAME asks the platform to exit");
  }
  {
    nova::Sim s;
    s.tap(nova::Menu);
    s.tap(nova::DPadDown); s.tap(nova::DPadDown);
    s.tap(nova::A);   // invert look on
    s.tap(nova::B);
    float pitch0 = s.frame().camera.pitch;
    s.step(stick(0, 0, 0, 1), 20);
    CHECK(s.frame().camera.pitch < pitch0, "INVERT LOOK inverts the vertical look");
  }
  {
    nova::Sim s;
    s.idle();
    CHECK(s.shows("FPS"), "FPS counter is always shown");
    CHECK(!s.shows("CONNECT A CONTROLLER"), "no controller warning while one is connected");
    s.connected = false;
    s.idle();
    CHECK(s.shows("CONNECT A CONTROLLER"), "unplugged controller is reported on screen");
  }
  {
    nova::Sim s;   // the whole objective: visit the three beacons (waypoints avoid pillars and the monolith)
    s.idle();
    walk_to(s, 0, -5.2f);
    s.tap(nova::A);
    walk_to(s, -9.5f, -6.0f);
    walk_to(s, -9.5f, 1.2f);
    s.tap(nova::A);
    CHECK(s.shows("BEACON 2/3 ONLINE"), "the second beacon can be reached and activated");
    walk_to(s, -3.0f, 0.5f);
    walk_to(s, 3.0f, 0.5f);
    walk_to(s, 9.0f, 8.2f);
    s.tap(nova::A);
    CHECK(s.shows("FIRST CONTACT ESTABLISHED"), "all three beacons complete the objective");
    s.idle(600);
    CHECK(s.shows("FIRST CONTACT ESTABLISHED"), "the completion message stays on screen");
  }
  std::printf("%d/%d checks passed\n", checks - failures, checks);
  return failures ? 1 : 0;
}
