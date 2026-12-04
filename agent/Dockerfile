# VELLUR agent workspace: an isolated container where a headless OpenCode session edits a repository snapshot,
# runs its tests, takes real screenshots of the pages it changes and reports the changes. NOVA's quality gate then
# verifies the result in the same container (tests, a real browser, WebGL2, phone width) before it can count as done.
# No production secrets, no GitHub token, no Docker socket.
# node:22-bookworm already contains git, python3, curl and build tools. Playwright's Chromium headless shell
# (~250 MB on disk with its system libraries, memory only while a page is checked) is installed for NOVA's browser
# verification, `vellur-screenshot` and playwright-cli; installed by default (AGENT_BROWSER=0 skips it: pages can then
# never be verified).
FROM docker.io/library/node:22-bookworm
ARG OPENCODE_VERSION=1.19.5
ARG AGENT_BROWSER=1
# Browser tooling for NOVA's quality gate (docs/QUALITY.md), all pinned. @playwright/cli (Apache-2.0) is the agent's
# browser tool (skill `playwright-cli`); NOVA's own `nova-browser-check` and `vellur-screenshot` use the SAME
# playwright-core version the CLI pins, and the browser is installed by that version, so there is one browser
# revision that matches every client. axe-core (MPL-2.0) gives light accessibility checks. --ignore-scripts: no
# install scripts run. Upgrade: change PLAYWRIGHT_CLI_VERSION, rebuild, run the browser check in Settings → Agent tools.
ARG PLAYWRIGHT_CLI_VERSION=0.1.25
ARG AXE_VERSION=4.14.1
# Workflow & design intelligence (docs/intelligence/): Impeccable's deterministic design detector (Apache-2.0; the npm
# launcher + its pinned platform engine as an optional dependency; no install scripts). Telemetry off below. The
# vendored skills (agent/skills: Superpowers, Anthropic frontend-design, UI/UX Pro Max, nova-design, nova-operability) are copied below.
ARG IMPECCABLE_VERSION=4.13.2
# REA (Reverse Engineer Anything, MIT, github.com/morluto/rea), pinned; docs/REA.md. Needs Node >= 22.23.4 (rebuild
# with `--pull` if the cached node:22 base is older). --ignore-scripts: no install scripts run, so REA's bundled
# optional `frida` (process instrumentation) has no native binding and cannot load. Upgrade: change the version after
# reading its release notes, then `python3 dev/rea_e2e.py` and the tests. AGENT_REA=0 builds the image without it.
ARG AGENT_REA=1
ARG REA_VERSION=6.9.0
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
# The browser download is retried; if it still fails the image builds, NOVA's browser check reports "no browser" and
# every request that needs a page ends as unverified (never as done). Nothing here is exposed outside the container.
RUN npm install -g --no-audit --no-fund --ignore-scripts @playwright/cli@${PLAYWRIGHT_CLI_VERSION} axe-core@${AXE_VERSION} \
      impeccable@${IMPECCABLE_VERSION} \
 && ( IMPECCABLE_NO_TELEMETRY=1 DO_NOT_TRACK=1 impeccable --version || echo "WARNING: impeccable detector unavailable" ) \
 && PWV=$(node -p "require('$(npm root -g)/@playwright/cli/package.json').dependencies['playwright-core']") \
 && npm install -g --no-audit --no-fund --ignore-scripts playwright-core@${PWV} \
 && mkdir -p /usr/local/share/nova/skills /tmp/skills && cd /tmp/skills \
 && ( playwright-cli install --skills >/dev/null 2>&1 || true ) \
 && if [ -f .claude/skills/playwright-cli/SKILL.md ]; then cp -r .claude/skills/playwright-cli /usr/local/share/nova/skills/; \
    else echo "WARNING: playwright-cli skill not installed"; fi \
 && cd / && rm -rf /tmp/skills \
 && if [ "$AGENT_BROWSER" = "1" ]; then \
      ok=0; for i in 1 2 3; do \
        node "$(npm root -g)/playwright-core/cli.js" install --with-deps --only-shell chromium && ok=1 && break; sleep 10; done; \
      if [ "$ok" = "1" ]; then apt-get install -y --no-install-recommends fonts-liberation fonts-noto-color-emoji || true; \
        ls -d /opt/pw-browsers/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell; \
      else echo "WARNING: browser not installed; NOVA cannot verify pages and screenshots are unavailable"; fi; \
      rm -rf /var/lib/apt/lists/* /root/.npm; fi \
 && { chmod -R a+rX /opt/pw-browsers 2>/dev/null || true; }
RUN ( apt-get update && apt-get install -y --no-install-recommends python3-venv python3-pip \
      || echo "WARNING: python venv tools not installed" ) && rm -rf /var/lib/apt/lists/* \
 && npm install -g --no-audit --no-fund opencode-ai@${OPENCODE_VERSION} \
 && if [ "$AGENT_REA" = "1" ]; then \
      ( node -e 'const [a,b,c]=process.versions.node.split(".").map(Number);process.exit(a>22||(a===22&&(b>23||(b===23&&c>=4)))?0:1)' \
        || echo "WARNING: Node $(node -v) is older than REA needs (22.23.4); rebuild the image with --pull"; \
        npm install -g --no-audit --no-fund --ignore-scripts rea-agents@${REA_VERSION} && rea --version ) \
      || echo "WARNING: REA not installed; application analysis will be unavailable"; \
      rm -rf /root/.npm; fi \
 && useradd -m -u 10002 -s /bin/bash agent \
 && mkdir -p /work && chown agent:agent /work
COPY runner.py /usr/local/bin/vellur-runner.py
COPY vellur-screenshot /usr/local/bin/vellur-screenshot
COPY vellur-image /usr/local/bin/vellur-image
COPY nova-rea-mcp /usr/local/bin/nova-rea-mcp
COPY nova-browser-check /usr/local/bin/nova-browser-check
COPY skills /usr/local/share/nova/skills
USER 10002
WORKDIR /work
ENV AGENT_WORK=/work NO_UPDATE_NOTIFIER=1 IMPECCABLE_NO_TELEMETRY=1 DO_NOT_TRACK=1
EXPOSE 7070
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request,os,sys; r=urllib.request.Request('http://127.0.0.1:7070/healthz', headers={'x-runner-secret': os.environ.get('AGENT_RUNNER_SECRET','')}); sys.exit(0 if urllib.request.urlopen(r, timeout=4).status == 200 else 1)"
CMD ["python3", "/usr/local/bin/vellur-runner.py"]
