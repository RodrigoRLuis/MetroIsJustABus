// Applies the stored colour theme before the first paint (redesign-web-shell TD-005). A classic script loaded
// in <head> without async or defer, so it runs before the body is parsed. ThemeContext.tsx keeps the same rules.
(function () {
  var choice = "system";
  try {
    var stored = window.localStorage.getItem("mijab.theme");
    if (stored === "light" || stored === "dark" || stored === "system") {
      choice = stored;
    }
  } catch (error) {
    // Storage blocked: follow the system setting.
  }
  var dark =
    choice === "dark" ||
    (choice === "system" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
  // The tab icon is the logo in the same theme's version; its link is above this script in <head>.
  var icon = document.getElementById("app-icon");
  if (icon) {
    icon.setAttribute("href", dark ? "/brand/logo-dark.svg" : "/brand/logo-light.svg");
  }
})();
