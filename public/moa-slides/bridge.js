(() => {
  const app = "http://" + location.hostname + ":" + (Number(location.port) - 1);
  const send = (type, index) => window.top.postMessage({ type, index }, app);
  const plugin = window.Asc.plugin;
  plugin.init = () => {
    send("moa-slide-ready");
    plugin.attachEditorEvent("onChangeCurrentSlide", (index) =>
      send("moa-slide-position", index),
    );
    plugin.attachEditorEvent("onSlideShowEnd", () => send("moa-slide-ended"));
  };
  window.addEventListener("message", (e) => {
    if (e.source !== window.top || e.origin !== app) return;
    const { type, index } = e.data ?? {};
    // The change event is zero-based. GoToSlide takes a one-based slide number.
    if (
      type === "moa-slide-go" &&
      Number.isInteger(index) &&
      index >= 0 &&
      index < 1500
    )
      plugin.executeMethod("GoToSlide", [index + 1]);
    if (type === "moa-slide-start") plugin.executeMethod("StartSlideShow");
    if (type === "moa-slide-stop") plugin.executeMethod("EndSlideShow");
  });
})();
