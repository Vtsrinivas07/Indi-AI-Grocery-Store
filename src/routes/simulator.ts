import { Request, Response } from 'express';

export function renderSimulatorPage(_req: Request, res: Response): void {
  res.type('html').send(`<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Indi AI Kirana — Local Simulator</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 820px; margin: 24px auto; padding: 0 16px; background: #0f172a; color: #e2e8f0; }
    h1 { font-size: 1.4rem; margin-bottom: 4px; }
    .sub { color: #94a3b8; font-size: 0.9rem; margin-bottom: 16px; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 14px; margin-bottom: 14px; }
    label { display: block; font-size: 0.85rem; color: #cbd5e1; margin-top: 8px; }
    input, textarea { width: 100%; box-sizing: border-box; padding: 8px; margin-top: 4px; border-radius: 6px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; }
    button { margin-top: 10px; padding: 8px 14px; border: 0; border-radius: 6px; background: #10b981; color: #052e16; font-weight: 700; cursor: pointer; margin-right: 8px; }
    pre { background: #020617; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 0.82rem; }
  </style>
</head>
<body>
  <h1>Indi AI Kirana — MCP &amp; Backend Simulator</h1>
  <div class="sub">Test search_nearby_stores, search_products, create_orders, and store_reports locally without WhatsApp.</div>
  <div class="card">
    <label>x-api-key (BACKEND_API_KEY, leave blank if unconfigured locally)</label>
    <input id="apiKey" placeholder="optional BACKEND_API_KEY" />
    <label>Latitude / Longitude (Demo center: 17.4485, 78.3915)</label>
    <div style="display:flex;gap:8px;">
      <input id="lat" value="17.4485" />
      <input id="lng" value="78.3915" />
    </div>
    <label>Items JSON</label>
    <textarea id="items" rows="3">[{"name":"Tata Salt","qty":1},{"name":"Heritage Milk","qty":1},{"name":"White Bread","qty":1}]</textarea>
    <button onclick="callTool('search_nearby_stores', {lat:+lat.value, lng:+lng.value, radius_km:1.0})">1. Nearby Stores (1 km)</button>
    <button onclick="callTool('search_products', {lat:+lat.value, lng:+lng.value, items:JSON.parse(items.value)})">2. Search Products</button>
    <button onclick="callTool('store_reports', {})">3. Store Reports</button>
  </div>
  <pre id="out">Click a button above to invoke the Node.js MCP server (/mcp)...</pre>
  <script>
    async function callTool(name, args) {
      const out = document.getElementById('out');
      out.textContent = 'Running ' + name + '...';
      try {
        const headers = { 'Content-Type': 'application/json' };
        const key = document.getElementById('apiKey').value.trim();
        if (key) headers['x-api-key'] = key;
        const res = await fetch('/mcp', {
          method: 'POST',
          headers,
          body: JSON.stringify({ jsonrpc: '2.0', id: Date.now(), method: 'tools/call', params: { name, arguments: args } })
        });
        out.textContent = JSON.stringify(await res.json(), null, 2);
      } catch (e) {
        out.textContent = String(e);
      }
    }
  </script>
</body>
</html>`);
}
