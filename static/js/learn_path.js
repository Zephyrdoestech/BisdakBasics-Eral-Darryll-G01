document.addEventListener("DOMContentLoaded", () => {
  const pathRoots = document.querySelectorAll("[data-duopath]");
  if (!pathRoots.length) return;

  function drawTrail(root) {
    const track = root.querySelector(".duopath-track");
    const svg = root.querySelector("[data-duopath-trail]");
    if (!track || !svg) return;
    const nodes = Array.from(track.querySelectorAll(".duopath-node-wrap"));
    if (nodes.length < 2) {
      svg.replaceChildren();
      return;
    }

    const trackRect = track.getBoundingClientRect();
    if (!trackRect.width || !trackRect.height) return;
    svg.setAttribute("viewBox", `0 0 ${trackRect.width} ${trackRect.height}`);

    const points = nodes.map((node) => {
      const tile = node.querySelector(".duopath-tile") || node;
      const r = tile.getBoundingClientRect();
      return {
        x: r.left - trackRect.left + r.width / 2,
        y: r.top - trackRect.top + r.height / 2,
        node,
      };
    });

    const ns = "http://www.w3.org/2000/svg";
    const paths = [];
    for (let i = 0; i < points.length - 1; i += 1) {
      const a = points[i];
      const b = points[i + 1];
      const midY = (a.y + b.y) / 2;
      const path = document.createElementNS(ns, "path");
      path.setAttribute("d", `M ${a.x} ${a.y} C ${a.x} ${midY}, ${b.x} ${midY}, ${b.x} ${b.y}`);
      const aDone =
        a.node.classList.contains("duopath-node-wrap--completed") ||
        a.node.classList.contains("duopath-node-wrap--unlocked");
      const bUnlocked = !b.node.classList.contains("duopath-node-wrap--locked");
      const aCurrent = a.node.classList.contains("duopath-node-wrap--current");
      let cls = "duopath-trail-segment";
      if (aDone && bUnlocked) {
        cls += " duopath-trail-segment--done";
      } else if (aCurrent) {
        cls += " duopath-trail-segment--active";
      }
      path.setAttribute("class", cls);
      paths.push(path);
    }
    svg.replaceChildren(...paths);
  }

  const drawAllTrails = () => pathRoots.forEach(drawTrail);
  drawAllTrails();
  window.requestAnimationFrame(drawAllTrails);
  let resizeFrame = 0;
  window.addEventListener("resize", () => {
    window.cancelAnimationFrame(resizeFrame);
    resizeFrame = window.requestAnimationFrame(drawAllTrails);
  });

  function closeAll(exceptPopover = null) {
    document.querySelectorAll("[data-duopath] .duopath-popover").forEach((pop) => {
      if (pop === exceptPopover) return;
      pop.hidden = true;
      const owner = pop.closest(".duopath-node-wrap")?.querySelector("[data-path-tile]");
      if (owner) owner.setAttribute("aria-expanded", "false");
    });
  }

  function openTilePopover(tile) {
    const popoverId = tile.getAttribute("aria-controls");
    const popover = popoverId ? document.getElementById(popoverId) : null;
    if (!popover) return;
    const willOpen = popover.hidden;
    closeAll();
    if (willOpen) {
      popover.hidden = false;
      tile.setAttribute("aria-expanded", "true");
    }
  }

  pathRoots.forEach((root) => {
    root.addEventListener("click", (event) => {
      const jumpBtn = event.target.closest("[data-jump-current]");
      if (jumpBtn) {
        closeAll();
        const activeTile = root.querySelector(".duopath-tile--current");
        if (activeTile) {
          activeTile.scrollIntoView({ behavior: "smooth", block: "center" });
          activeTile.focus({ preventScroll: true });
          openTilePopover(activeTile);
        }
        return;
      }

      const tile = event.target.closest("[data-path-tile]");
      if (!tile) return;

      event.stopPropagation();
      if (tile.dataset.tileState === "locked") {
        tile.classList.remove("is-shaking");
        void tile.offsetWidth;
        tile.classList.add("is-shaking");
      }
      openTilePopover(tile);
    });
  });

  document.addEventListener("click", (event) => {
    if (!event.target.closest(".duopath-node-wrap")) {
      closeAll();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeAll();
    }
  });
});
