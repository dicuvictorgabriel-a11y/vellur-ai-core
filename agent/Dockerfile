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
# Native Xbox games (docs/XBOX.md): llvm-mingw (Apache-2.0 WITH LLVM-exception / mingw-w64 licences; open source, so
# no Microsoft SDK licence is accepted on the owner's behalf), pinned by release and SHA-256 and trimmed to the x64
# target (~380 MB on disk, nothing in memory until a game compiles); glslang (HLSL validation); openappx (MIT; pack,
# inspect) in its own venv. AGENT_XBOX=0 builds the image without them: Xbox requests then end as unverified.
# Upgrade: change the release + SHA-256, rebuild, run `nova-xbox doctor` and `python3 dev/xbox_e2e.py`.
ARG AGENT_XBOX=1
ARG LLVM_MINGW_RELEASE=20261117
ARG LLVM_MINGW_SHA256=e7a15a49a2ea95e9f3d8a9d0cfabe5052a4b10fb4777cc54de5a8c27b64bb701
ARG OPENAPPX_VERSION=0.7.0
# Godot Engine 3.6 (MIT) for full 3D Xbox games (docs/XBOX-ENGINES.md): the Linux headless editor (exports and runs the
# headless tests) and the two official UWP export templates, pinned by SHA-512/SHA-256 in
# xbox/engines/godot3/engine.json and fetched by its fetch.py (~90 MB on disk, nothing in memory until a game builds).
# AGENT_GODOT=0 builds the image without it: "engine": "godot3" requests then end as unverified.
ARG AGENT_GODOT=1
ARG AGENT_GODOT4=1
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
      || echo "WARNING: python venv tools not installed" ) \
 && if [ "$AGENT_XBOX" = "1" ]; then ( set -e; \
      apt-get install -y --no-install-recommends glslang-tools xz-utils; \
      f=llvm-mingw-${LLVM_MINGW_RELEASE}-ucrt-ubuntu-22.04-x86_64; \
      curl -fsSL --retry 3 -o /tmp/lm.tar.xz https://github.com/mstorsjo/llvm-mingw/releases/download/${LLVM_MINGW_RELEASE}/$f.tar.xz; \
      echo "${LLVM_MINGW_SHA256}  /tmp/lm.tar.xz" | sha256sum -c -; \
      tar -xJf /tmp/lm.tar.xz -C /opt && mv /opt/$f /opt/llvm-mingw && rm /tmp/lm.tar.xz; \
      cd /opt/llvm-mingw && rm -rf aarch64-w64-mingw32 armv7-w64-mingw32 i686-w64-mingw32 lib/liblldb* bin/lldb*; \
      python3 -m venv /opt/nova-xbox && /opt/nova-xbox/bin/pip install --no-cache-dir openappx==${OPENAPPX_VERSION}; \
      /opt/llvm-mingw/bin/x86_64-w64-mingw32uwp-clang++ --version | head -1 ) \
      || echo "WARNING: Xbox toolchain not installed; native Xbox builds will be unavailable"; fi \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g --no-audit --no-fund opencode-ai@${OPENCODE_VERSION} \
 && if [ "$AGENT_REA" = "1" ]; then \
      ( node -e 'const [a,b,c]=process.versions.node.split(".").map(Number);process.exit(a>22||(a===22&&(b>23||(b===23&&c>=4)))?0:1)' \
        || echo "WARNING: Node $(node -v) is older than REA needs (22.23.4); rebuild the image with --pull"; \
        npm install -g --no-audit --no-fund --ignore-scripts rea-agents@${REA_VERSION} && rea --version ) \
      || echo "WARNING: REA not installed; application analysis will be unavailable"; \
      rm -rf /root/.npm; fi \
 && useradd -m -u 10002 -s /bin/bash agent \
 && mkdir -p /work && chown agent:agent /work
# Independent of the legacy Xbox/UWP toolchain. Share its checksum-pinned range installer.
COPY tools/godot4/engine.json xbox/engines/godot3/fetch.py /tmp/godot4/
RUN if [ "$AGENT_GODOT4" = "1" ]; then python3 /tmp/godot4/fetch.py /opt/nova-godot4 \
      && /opt/nova-godot4/godot --headless --version; fi && rm -rf /tmp/godot4
COPY nova-godot4 /usr/local/bin/nova-godot4
COPY xbox/engines/godot3/engine.json xbox/engines/godot3/fetch.py /tmp/godot3/
# The rendered playtest (`nova-xbox playtest`, docs/GAMECRAFT.md) plays the game with Godot's X11 runtime of the same
# release under Xvfb with Mesa's software renderer (llvmpipe). Nothing is exposed; the virtual display lives per run.
# ffmpeg: `nova-assets audio` measures the game's sound files (loudness, peak, silence; docs/GAME-FEEL.md).
RUN if [ "$AGENT_XBOX" = "1" ] && [ "$AGENT_GODOT" = "1" ]; then \
      ( python3 /tmp/godot3/fetch.py /opt/godot && /opt/godot/godot --version ) \
      || { rm -rf /opt/godot; echo "WARNING: Godot not installed; godot3 Xbox games will be unavailable"; }; \
      ( apt-get update && apt-get install -y --no-install-recommends xvfb xauth libgl1 libglx-mesa0 libgl1-mesa-dri ffmpeg \
          libxcursor1 libxinerama1 libxrandr2 libxi6 libxext6 && rm -rf /var/lib/apt/lists/* ) \
      || echo "WARNING: virtual display not installed; rendered playtests will be unavailable"; fi \
 && rm -rf /tmp/godot3 && { chmod -R a+rX /opt/godot 2>/dev/null || true; }
# Unity (docs/UNITY.md): no Unity editor here. nova-unity's C# syntax check uses tree-sitter-c-sharp (MIT) in its own
# venv (~10 MB); Unity itself runs only in each game's GitHub Actions workflow.
RUN ( python3 -m venv /opt/nova-unity && /opt/nova-unity/bin/pip install --no-cache-dir tree-sitter==0.27.0 \
      tree-sitter-c-sharp==0.24.0 ) || { rm -rf /opt/nova-unity; echo "WARNING: C# syntax check not installed"; }
COPY runner.py /usr/local/bin/vellur-runner.py
COPY vellur-screenshot /usr/local/bin/vellur-screenshot
COPY vellur-image /usr/local/bin/vellur-image
COPY nova-rea-mcp /usr/local/bin/nova-rea-mcp
COPY nova-browser-check /usr/local/bin/nova-browser-check
COPY nova-webcheck /usr/local/bin/nova-webcheck
COPY nova-xbox /usr/local/bin/nova-xbox
COPY nova-unity /usr/local/bin/nova-unity
COPY nova-director /usr/local/bin/nova-director
# nova-assets reads the curated CC0 index from /usr/local/share/nova/xbox/assets (copied with xbox/ below).
COPY nova-assets /usr/local/bin/nova-assets
COPY nova-capabilities /usr/local/bin/nova-capabilities
COPY nova-critic /usr/local/bin/nova-critic
COPY tools /usr/local/share/nova/tools
COPY xbox /usr/local/share/nova/xbox
COPY unity /usr/local/share/nova/unity
COPY skills /usr/local/share/nova/skills
USER 10002
WORKDIR /work
ENV AGENT_WORK=/work NO_UPDATE_NOTIFIER=1 IMPECCABLE_NO_TELEMETRY=1 DO_NOT_TRACK=1
EXPOSE 7070
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request,os,sys; r=urllib.request.Request('http://127.0.0.1:7070/healthz', headers={'x-runner-secret': os.environ.get('AGENT_RUNNER_SECRET','')}); sys.exit(0 if urllib.request.urlopen(r, timeout=4).status == 200 else 1)"
CMD ["python3", "/usr/local/bin/vellur-runner.py"]
