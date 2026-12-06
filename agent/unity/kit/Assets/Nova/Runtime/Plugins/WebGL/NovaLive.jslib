// NOVA Live Game bridge for Unity WebGL builds (docs/UNITY.md). NovaLive.cs calls NovaLiveState twice a second with a
// small JSON snapshot; nova-live.js (loaded by the Nova WebGL template) keeps it for the Live page and nova-webcheck.
mergeInto(LibraryManager.library, {
  NovaLiveState: function (ptr) {
    try {
      var text = UTF8ToString(ptr);
      if (typeof window !== "undefined" && window.__novaLive) window.__novaLive.state(JSON.parse(text));
    } catch (e) { /* never break the game for a snapshot */ }
  }
});
