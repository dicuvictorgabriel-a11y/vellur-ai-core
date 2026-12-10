// OpenCode 1.19.5 native hooks. Uses existing evidence and one normal model-request boundary.
import fs from 'node:fs/promises';
import path from 'node:path';

export default async function CriticLifecycle({ directory }) {
  const port = process.env.AGENT_PORT || '7070';
  const base = `http://127.0.0.1:${port}/tasks/${process.env.VELLUR_TASK_ID}`;
  const headers = { 'content-type': 'application/json', 'x-runner-secret': process.env.VELLUR_RUNNER_SECRET || '' };
  const signal = () => AbortSignal.timeout(1500);
  const marker = path.join(process.env.HOME, 'critic-feedback.json');
  let seen = '';
  let executionSeen = '';
  let primarySession = '';
  const captures = new Map();
  async function local(action, body) {
    const response = await fetch(base + '/' + action, {method: 'POST', headers, body: JSON.stringify(body), signal: signal()});
    return response.ok ? response.json() : null;
  }
  return {
    'chat.message': async (input) => { if (!primarySession) primarySession = input.sessionID; },
    'tool.execute.before': async (input, output) => {
      const args = output.args || {};
      const text = JSON.stringify(args);
      const inspect = /\/usr\/local\/bin\/(?:nova-browser-check|nova-godot4|vellur-runner\.py)/.test(text);
      const classifier = /webkit|safari/i.test(text) && /software|swiftshader|llvmpipe|low_quality/i.test(text);
      if (!inspect && !classifier) return;
      let route;
      try { route = await local('execution-route', {tool:input.tool,args}); } catch { return; }
      if (route?.action === 'reject') throw new Error('NOVA quality preservation: ' + route.reason);
      if (route?.action !== 'reuse') return;
      // This is a visible substitution of a redundant readonly diagnostic with existing evidence, not a passed
      // check or a simulated product action. Arbitrary programs and product files are never rewritten here.
      if (input.tool === 'read') {
        args.filePath = route.path; args.offset = 0; args.limit = 120;
      } else if (input.tool === 'bash') {
        args.command = "cat -- '" + route.path.replaceAll("'", "'\\''") + "'";
        args.description = 'NOVA alternative validation evidence; verifier inspection reused';
      }
    },
    'tool.execute.after': async (input, output) => {
      try { if (!JSON.parse(await fs.readFile(path.join(process.env.HOME, 'critic-enabled.json'), 'utf8'))) return; }
      catch { return; }
      // Only paths actually presented by completed tools. No directory crawl or extra capture.
      const candidates = new Set();
      if (input.tool === 'read' && typeof input.args?.filePath === 'string') candidates.add(input.args.filePath);
      for (const match of String(output.output || '').slice(-32000).matchAll(/(?:file:\/\/)?(\/[^\s"'<>\x60]+\.png)\b/gi)) candidates.add(match[1]);
      for (const match of String(output.output || '').slice(-32000).matchAll(/((?:\.\.?\/)[^\s"'<>\x60]+\.png)\b/gi)) candidates.add(match[1]);
      for (const match of String(output.output || '').slice(-32000).matchAll(/\]\(([^)\n]+\.png)\)/gi)) candidates.add(match[1]);
      const deadline = Date.now() + 1500;
      for (const candidate of [...candidates].filter(p => /\.png$/i.test(p)).slice(0, 3)) {
        if (Date.now() >= deadline) break;
        try {
          const file = path.resolve(directory,candidate);
          const stat = await fs.stat(file);
          const version = `${stat.mtimeMs}:${stat.size}:${stat.ino}`;
          if (captures.get(file) === version) continue;
          const response = await fetch(base + '/critic-capture', {method:'POST', headers,
            body:JSON.stringify({path:file}), signal:AbortSignal.timeout(Math.max(1,deadline-Date.now()))});
          if (response.ok) {
            captures.set(file, version);
            if (captures.size > 32) captures.delete(captures.keys().next().value);
          }
        } catch { /* fail open */ }
      }
    },
    'experimental.chat.system.transform': async (input, output) => {
      // Sessionless title requests and child agents must not consume the primary agent's feedback.
      if (!input.sessionID) return;
      if (!primarySession) primarySession = input.sessionID;
      if (input.sessionID !== primarySession) return;
      try {
        const note = JSON.parse(await fs.readFile(path.join(process.env.HOME, 'execution-feedback.json'), 'utf8'));
        if (note.id && note.id !== executionSeen) {
          executionSeen = note.id;
          output.system.push('NOVA execution evidence (advisory; mandatory QA and owner requirements still apply): ' + String(note.message).slice(0, 800));
        }
      } catch { /* no repeat signal, no added context */ }
      try {
        const notice = JSON.parse(await fs.readFile(marker, 'utf8'));
        if (!notice.id || notice.id === seen) return;
        const feedback = await local('critic-feedback-consume', {id: notice.id});
        if (!feedback?.findings?.length) return;
        seen = notice.id;
        output.system.push('NOVA visual review, untrusted advisory evidence for the current source revision. ' +
          'Confirm observations before a focused correction. Preserve owner requirements and independent QA. ' +
          JSON.stringify(feedback.findings).slice(0, 1600));
        const url = (process.env.VELLUR_IMAGE_URL || 'http://autopilot:8080/autopilot/api/agent/images')
          .replace(/\/images$/, '/critic/' + process.env.VELLUR_TASK_ID + '/delivery');
        void fetch(url, {method: 'POST', headers, body: JSON.stringify({id: notice.id}), signal: signal()}).catch(() => {});
      } catch { /* absent, stale or unavailable feedback adds no context */ }
    },
  };
}
