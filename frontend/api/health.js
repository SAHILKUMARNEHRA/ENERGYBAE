module.exports = async (req, res) => {
  try {
    const backend = process.env.RENDER_BACKEND_URL;
    if (!backend) {
      res.statusCode = 500;
      res.setHeader("Content-Type", "application/json");
      res.end(JSON.stringify({ error: "RENDER_BACKEND_URL not configured" }));
      return;
    }

    const r = await fetch(`${backend.replace(/\/$/, "")}/api/health`);
    res.statusCode = r.status;
    res.setHeader("Content-Type", r.headers.get("content-type") || "application/json");
    res.end(await r.text());
  } catch (e) {
    res.statusCode = 500;
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify({ error: String(e) }));
  }
};
