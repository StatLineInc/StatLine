const published = [
  "/", "/architecture", "/changelog", "/docs", "/docs/api", "/docs/local",
  "/examples", "/get-started", "/open-source", "/playground", "/product/adapters",
  "/product/api", "/product/devkit", "/product/local", "/product/scorer",
  "/product/statpacks", "/solutions/competition", "/solutions/data-teams",
  "/solutions/developers", "/solutions/organizations", "/status"
];

export function sitemapEntries() {
  return published.map(path => ({
    url: "https://statline.dev" + (path === "/" ? path : path + "/"),
  }));
}

export function sitemapXml() {
  const urls = sitemapEntries().map(({ url }) =>
    `  <url><loc>${url.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")}</loc></url>`
  );
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...urls,
    "</urlset>",
    "",
  ].join("\n");
}
