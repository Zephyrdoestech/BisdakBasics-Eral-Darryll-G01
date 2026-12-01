document.addEventListener("DOMContentLoaded", () => {
  const pathRoots = document.querySelectorAll("[data-duopath]");
  if (!pathRoots.length) return;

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
