const http = require("http");
const https = require("https");

module.exports = (req, res) => {
  const backend = process.env.RENDER_BACKEND_URL;
  if (!backend) {
    res.statusCode = 500;
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify({ error: "RENDER_BACKEND_URL not configured" }));
    return;
  }

  const base = new URL(backend.endsWith("/") ? backend : backend + "/");
  const client = base.protocol === "https:" ? https : http;

  const filename = encodeURIComponent(req.query.filename || "");
  const path = `${base.pathname.replace(/\/$/, "")}/api/download/${filename}`;

  const proxyReq = client.request(
    {
      protocol: base.protocol,
      hostname: base.hostname,
      port: base.port || (base.protocol === "https:" ? 443 : 80),
      method: req.method,
      path,
      headers: {
        ...req.headers,
        host: base.hostname,
      },
    },
    (proxyRes) => {
      res.statusCode = proxyRes.statusCode || 500;
      for (const [k, v] of Object.entries(proxyRes.headers)) {
        if (v !== undefined) res.setHeader(k, v);
      }
      proxyRes.pipe(res);
    }
  );

  proxyReq.on("error", (err) => {
    res.statusCode = 502;
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify({ error: String(err) }));
  });

  req.pipe(proxyReq);
};
