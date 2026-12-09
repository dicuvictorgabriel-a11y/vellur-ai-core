// Adapt to existing game input actions. Values are screen-space intent, independent of engine signs.
// Each element owns one pointer. Place the look region on the right, with buttons layered above it.
export function mobileControls({ stick, look, throttle, brake, action, radius = 52, deadzone = 0.15 }) {
  const state = { mode: 'foot', right: 0, forward: 0, steer: 0, accelerate: false, brake: false, action: false };
  const handles = new Map();
  const events = new AbortController();
  const on = (el, type, fn) => el.addEventListener(type, fn, { signal: events.signal });
  let yaw = 0, pitch = 0;

  function bind(el, enabled, update, end) {
    if (!el) return;
    el.style.touchAction = 'none';
    on(el, 'pointerdown', e => {
      if (!enabled() || handles.has(el) || (e.pointerType === 'mouse' && e.button !== 0)) return;
      el.setPointerCapture(e.pointerId);
      handles.set(el, { id: e.pointerId, x: e.clientX, y: e.clientY, prevX: e.clientX, prevY: e.clientY, end });
      update(e, handles.get(el));
    });
    on(el, 'pointermove', e => {
      const p = handles.get(el);
      if (p?.id !== e.pointerId) return;
      update(e, p);
      p.prevX = e.clientX;
      p.prevY = e.clientY;
    });
    const finish = e => {
      if (handles.get(el)?.id !== e.pointerId) return;
      handles.delete(el);
      end();
    };
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) on(el, type, finish);
  }

  const scale = n => Math.max(0, Math.min(1, (n / radius - deadzone) / (1 - deadzone)));
  bind(stick, () => true, (e, p) => {
    const x = e.clientX - p.x, y = p.y - e.clientY;
    if (state.mode === 'vehicle') state.steer = Math.sign(x) * scale(Math.abs(x));
    else {
      const length = Math.hypot(x, y);
      const gain = length ? scale(length) / length : 0;
      state.right = x * gain;
      state.forward = y * gain;
    }
  }, () => { state.right = state.forward = state.steer = 0; });

  bind(look, () => true, (e, p) => {
    yaw += e.clientX - p.prevX;
    pitch += p.prevY - e.clientY;
  }, () => { yaw = pitch = 0; });

  function hold(el, key, enabled) {
    bind(el, enabled, () => { state[key] = true; }, () => { state[key] = false; });
  }
  hold(throttle, 'accelerate', () => state.mode === 'vehicle');
  hold(brake, 'brake', () => state.mode === 'vehicle');
  hold(action, 'action', () => true);
  const showPedals = () => {
    for (const pedal of [throttle, brake]) if (pedal) pedal.hidden = state.mode !== 'vehicle';
  };
  showPedals();

  function reset() {
    for (const [el, p] of handles) {
      handles.delete(el);
      p.end();
      if (el.hasPointerCapture(p.id)) el.releasePointerCapture(p.id);
    }
    yaw = pitch = 0;
  }
  on(window, 'blur', reset);
  on(document, 'visibilitychange', () => { if (document.hidden) reset(); });
  return {
    read: () => ({ ...state }),
    takeLook: () => { const delta = { yaw, pitch }; yaw = pitch = 0; return delta; },
    setMode: mode => {
      if (mode !== 'foot' && mode !== 'vehicle') throw new RangeError('unknown control mode');
      if (state.mode !== mode) { reset(); state.mode = mode; showPedals(); }
    },
    dispose: () => { reset(); events.abort(); },
  };
}
