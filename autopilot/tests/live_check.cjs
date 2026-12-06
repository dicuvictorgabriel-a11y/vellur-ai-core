// Live Game Studio, real engine (autopilot/tests/test_live.py): a parent page embeds the game exactly like the Live
// page does (sandboxed frame, postMessage only) and drives the fixture game (tests/fixtures/live-pad), which reports
// what Godot itself reads from the controller. Prints one JSON object with the observations; the test judges them.
// Usage: node live_check.cjs <parent url> <out dir>
const fs = require("fs");
let pw;
try { pw = require("playwright-core"); } catch (e) { pw = require("playwright"); }

(async () => {
  const [url, out] = process.argv.slice(2);
  const browser = await pw.chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"] });
  const res = { steps: {} };
  try {
    const page = await browser.newPage({ viewport: { width: 1000, height: 600 } });
    const t0 = Date.now();
    await page.goto(url);
    await page.waitForFunction(() => window.last && window.last.probes && window.last.probes.player, null, { timeout: 150000 });
    res.load_s = (Date.now() - t0) / 1000;
    const P = () => page.evaluate(() => window.last.probes.player);
    const settle = async () => {   // two fresh snapshots after the change (the game reports every 0.5 s)
      const n = await page.evaluate(() => window.states.length);
      await page.waitForFunction((n) => window.states.length >= n + 2, n, { timeout: 30000 });
    };
    const pad = async (axes, down) => {
      await page.evaluate(([axes, down]) => { const b = Array(17).fill(0); for (const [i, v] of down) b[i] = v; return live("setPad", { axes, buttons: b }); }, [axes, down]);
      await settle();
      return P();
    };
    res.steps.connected = await pad([0, 0, 0, 0], []);
    res.steps.held = await pad([0.5, -1, -0.25, 0.75], [[6, 0.4], [7, 1], [0, 1], [4, 1], [12, 1], [9, 1], [10, 1]]);
    res.steps.partial = await pad([0.5, -1, -0.25, 0.75], [[6, 0.1], [7, 0.6]]);
    res.steps.released = await pad([0, 0, 0, 0], []);
    res.steps.others = await pad([0, 0, 0, 0], [[1, 1], [2, 1], [3, 1], [5, 1], [8, 1], [11, 1], [13, 1], [14, 1], [15, 1]]);
    // Tab switch while buttons are held: the frame releases everything by itself.
    await pad([1, 0, 0, 0], [[0, 1], [7, 1]]);
    const game = page.frames().find((f) => f !== page.mainFrame());
    await game.evaluate(() => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await settle();
    res.steps.after_hidden = await P();
    await game.evaluate(() => { delete document.hidden; });
    await pad([0, 0, 0, 0], [[3, 1]]);
    await page.evaluate(() => live("padOff"));
    await settle();
    res.steps.off = await P();
    // Capture: rolling buffer → clip, screenshot, evidence.
    res.buffer_started = await page.evaluate(() => live("startBuffer", 30000));
    await pad([0, 0, 0, 0], [[0, 1]]);   // A plays the fixture's tone: audible in the clip
    await page.waitForTimeout(4000);
    const blobs = await page.evaluate(async () => {
      const toB64 = async (b) => { const a = new Uint8Array(await b.arrayBuffer()); let s = ""; for (let i = 0; i < a.length; i++) s += String.fromCharCode(a[i]); return btoa(s); };
      const shot = await live("screenshot");
      const clip = await live("clip", 30);
      return { shot: await toB64(shot), shotType: shot.type, clip: await toB64(clip), clipType: clip.type };
    });
    fs.writeFileSync(out + "/shot.png", Buffer.from(blobs.shot, "base64"));
    fs.writeFileSync(out + "/clip.webm", Buffer.from(blobs.clip, "base64"));
    res.shot_type = blobs.shotType;
    res.clip_type = blobs.clipType;
    await page.evaluate(() => live("padOff"));
    const ev = await page.evaluate(() => live("evidence", 30));
    res.evidence = { states: ev.states.length, inputs: ev.inputs.length, has_last: !!ev.last, keys: Object.keys(ev) };
    // Isolation: the game's origin is opaque and it cannot touch the embedding page.
    res.frame_origin = await game.evaluate(() => self.origin);
    res.frame_reads_parent = await game.evaluate(() => { try { return !!window.parent.document; } catch (e) { return false; } });
    res.frame_storage = await game.evaluate(() => { try { return typeof localStorage.length; } catch (e) { return "blocked"; } });
    res.ok = true;
  } catch (e) {
    res.ok = false;
    res.error = String(e && e.stack || e).slice(0, 1500);
  } finally {
    await browser.close();
  }
  process.stdout.write(JSON.stringify(res));
})();
