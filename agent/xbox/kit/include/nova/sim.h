// NOVA Xbox Kit — headless simulation for deterministic gameplay tests on the Linux build host (no GPU, no console).
// The same game code that runs on Xbox is stepped with scripted controller input; tests read the produced Frame.
#pragma once
#include <memory>
#include "nova/kit.h"

namespace nova {

class Sim {
 public:
  bool connected = true;   // false simulates an unplugged controller
  Sim() : game_(create_game()) {
    stats_.adapter = "headless";
    stats_.platform = "headless";
    stats_.width = 1920;
    stats_.height = 1080;
    stats_.fps = 60;
    stats_.frame_ms = 16.7f;
    game_->start(frame_);
  }
  // Holds `pad` for `frames` frames of 1/60 s.
  const Frame& step(const Pad& pad, int frames = 1) {
    for (int i = 0; i < frames; ++i) {
      in_.prev = in_.pad;
      in_.pad = pad;
      in_.pad.connected = connected;
      in_.dt = 1.0f / 60.0f;
      in_.time += in_.dt;
      frame_.clear_dynamic();
      game_->update(in_, stats_, frame_);
    }
    return frame_;
  }
  // One press-and-release of a button.
  const Frame& tap(uint32_t button) { Pad p; p.buttons = button; step(p, 1); return step(Pad{}, 1); }
  const Frame& idle(int frames = 1) { return step(Pad{}, frames); }
  const Frame& frame() const { return frame_; }
  bool shows(const std::string& text) const {
    for (const Text& t : frame_.texts) if (t.s.find(text) != std::string::npos) return true;
    return false;
  }

 private:
  std::unique_ptr<Game> game_;
  Frame frame_;
  Input in_;
  Stats stats_;
};

}  // namespace nova
