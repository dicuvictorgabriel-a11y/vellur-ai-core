// NOVA Game Studio bridge for Unity WebGL builds (docs/GAME-STUDIO.md). NovaStudioBridge.cs answers commands from the
// Game Studio page and reports edits made in the scene; nova-live.js forwards both through postMessage.
mergeInto(LibraryManager.library, {
  NovaStudioReply: function (ptr) {
    try {
      var text = UTF8ToString(ptr);
      if (typeof window !== "undefined" && window.__novaLive && window.__novaLive.studioReply) window.__novaLive.studioReply(JSON.parse(text));
    } catch (e) { console.error("NOVA Game Studio reply: " + e); }
  },
  NovaStudioEvent: function (ptr) {
    try {
      var text = UTF8ToString(ptr);
      if (typeof window !== "undefined" && window.__novaLive && window.__novaLive.studioEvent) window.__novaLive.studioEvent(JSON.parse(text));
    } catch (e) { console.error("NOVA Game Studio event: " + e); }
  }
});
