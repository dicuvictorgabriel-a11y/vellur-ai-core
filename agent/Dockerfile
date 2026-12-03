# VELLUR agent workspace: an isolated container where a headless OpenCode session edits a repository snapshot,
# runs its tests, takes real screenshots of the pages it changes and reports the changes.
# No production secrets, no GitHub token, no Docker socket.
# node:22-bookworm already contains git, python3, curl and build tools. Playwright's Chromium headless shell
# (~250 MB on disk with its system libraries, memory only while a screenshot is taken) is installed for
# `vellur-screenshot`; installed by default (build with AGENT_BROWSER=0 to skip it).
FROM docker.io/library/node:22-bookworm
ARG OPENCODE_VERSION=1.19.5
ARG AGENT_BROWSER=1
ARG PLAYWRIGHT_VERSION=1.55.0
# REA (Reverse Engineer Anything, MIT, github.com/morluto/rea), pinned; docs/REA.md. Needs Node >= 22.23.4 (rebuild
# with `--pull` if the cached node:22 base is older). --ignore-scripts: no install scripts run, so REA's bundled
# optional `frida` (process instrumentation) has no native binding and cannot load. Upgrade: change the version after
# reading its release notes, then `python3 dev/rea_e2e.py` and the tests. AGENT_REA=0 builds the image without it.
ARG AGENT_REA=1
ARG REA_VERSION=6.9.0
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
# The browser is optional: if its download fails the image still builds and `vellur-screenshot` explains that
# screenshots are unavailable (the agent reports it instead of inventing previews).
RUN if [ "$AGENT_BROWSER" = "1" ]; then \
      ( npx -y playwright@${PLAYWRIGHT_VERSION} install --with-deps --only-shell chromium \
        && apt-get install -y --no-install-recommends fonts-liberation fonts-noto-color-emoji ) \
      || echo "WARNING: browser not installed; screenshots will be unavailable"; \
      rm -rf /var/lib/apt/lists/* /root/.npm; fi \
 && ( apt-get update && apt-get install -y --no-install-recommends python3-venv python3-pip \
      || echo "WARNING: python venv tools not installed" ) && rm -rf /var/lib/apt/lists/* \
 && npm install -g --no-audit --no-fund opencode-ai@${OPENCODE_VERSION} playwright-core@${PLAYWRIGHT_VERSION} \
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
USER 10002
WORKDIR /work
ENV AGENT_WORK=/work NO_UPDATE_NOTIFIER=1
EXPOSE 7070
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request,os,sys; r=urllib.request.Request('http://127.0.0.1:7070/healthz', headers={'x-runner-secret': os.environ.get('AGENT_RUNNER_SECRET','')}); sys.exit(0 if urllib.request.urlopen(r, timeout=4).status == 200 else 1)"
CMD ["python3", "/usr/local/bin/vellur-runner.py"]
