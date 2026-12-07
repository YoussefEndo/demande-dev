(function () {
    "use strict";

    var stage = document.querySelector("[data-scene3d]");
    var panel = document.querySelector(".auth-panel");
    if (!stage) return;

    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) return;

    var rect = null;

    function updateRect() {
        rect = stage.getBoundingClientRect();
    }
    updateRect();
    window.addEventListener("resize", updateRect);

    var targetRx = 62, targetRy = 0;
    var curRx = targetRx, curRy = targetRy;
    var panelTiltX = 0, panelTiltY = 0;
    var curPanelX = 0, curPanelY = 0;

    document.addEventListener("mousemove", function (e) {
        if (!rect) updateRect();
        var cx = rect.left + rect.width / 2;
        var cy = rect.top + rect.height / 2;
        var dx = (e.clientX - cx) / (rect.width / 2);
        var dy = (e.clientY - cy) / (rect.height / 2);
        dx = Math.max(-1, Math.min(1, dx));
        dy = Math.max(-1, Math.min(1, dy));
        targetRx = 62 + dy * -6;
        targetRy = dx * 14;
        panelTiltX = dy * -3;
        panelTiltY = dx * 4;
    });

    function tick() {
        curRx += (targetRx - curRx) * 0.08;
        curRy += (targetRy - curRy) * 0.08;
        stage.style.setProperty("--rx", curRx.toFixed(2) + "deg");
        stage.style.setProperty("--ry", curRy.toFixed(2) + "deg");
        curPanelX += (panelTiltX - curPanelX) * 0.08;
        curPanelY += (panelTiltY - curPanelY) * 0.08;
        if (panel) {
            panel.style.transform =
                "rotateX(" + curPanelX.toFixed(2) + "deg) rotateY(" + curPanelY.toFixed(2) + "deg)";
        }
        requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
})();
