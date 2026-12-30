(() => {
  const dashboard = document.querySelector(".studio-dashboard");
  if (
    !dashboard ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    !("IntersectionObserver" in window)
  ) {
    return;
  }

  const revealItems = dashboard.querySelectorAll(
    ".studio-welcome, .studio-section-heading, .studio-app-card"
  );
  const observer = new IntersectionObserver(
    (entries, currentObserver) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) {
          return;
        }

        entry.target.classList.add("studio-is-visible");
        currentObserver.unobserve(entry.target);
      });
    },
    { threshold: 0.12, rootMargin: "0px 0px -5% 0px" }
  );

  revealItems.forEach((item, index) => {
    item.style.setProperty(
      "--studio-reveal-delay",
      `${Math.min(index * 80, 480)}ms`
    );
    observer.observe(item);
  });

  dashboard.classList.add("studio-motion-ready");
})();
