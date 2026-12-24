import crypto from 'crypto';
import express, { Express, Request, Response } from 'express';
import { DbPoolLike } from './db';
import { createMcpRouterHandler } from './mcp/mcpServer';
import { apiKeyAuth } from './middleware/apiKeyAuth';
import { renderSimulatorPage } from './routes/simulator';
import {
  createOrders,
  searchNearbyStores,
  searchProducts,
  storeReports,
  updateDelivery,
} from './services/kiranaService';

export function createApp(pool: DbPoolLike): Express {
  const app = express();

  // Capture rawBody for Meta X-Hub-Signature-256 verification on /webhook/whatsapp
  app.use(
    express.json({
      limit: '2mb',
      verify: (req, _res, buf) => {
        (req as Request & { rawBody?: Buffer }).rawBody = buf;
      },
    }),
  );

  // Public health check & local simulator page
  app.get('/health', async (_req: Request, res: Response) => {
    try {
      await pool.query('SELECT 1');
      res.json({ status: 'ok', service: 'indi-kirana-app', database: 'connected' });
    } catch (err) {
      res.status(503).json({
        status: 'degraded',
        service: 'indi-kirana-app',
        database: 'unreachable',
        error: err instanceof Error ? err.message : String(err),
      });
    }
  });

  app.get('/simulator', renderSimulatorPage);

  // Standalone Meta WhatsApp verification + fallback webhook (if called directly without n8n)
  app.get('/webhook/whatsapp', (req: Request, res: Response) => {
    const mode = req.query['hub.mode'];
    const token = req.query['hub.verify_token'];
    const challenge = req.query['hub.challenge'];
    const expected = process.env.WHATSAPP_VERIFY_TOKEN || '';

    if (mode === 'subscribe' && expected && token === expected && typeof challenge === 'string') {
      res.status(200).type('text/plain').send(challenge);
      return;
    }
    res.status(403).json({ error: 'Webhook verification failed' });
  });

  app.post('/webhook/whatsapp', (req: Request, res: Response) => {
    const secret = process.env.WHATSAPP_APP_SECRET || '';
    if (secret) {
      const sig = req.header('x-hub-signature-256') || '';
      const raw = (req as Request & { rawBody?: Buffer }).rawBody || Buffer.from(JSON.stringify(req.body || {}));
      const expected = 'sha256=' + crypto.createHmac('sha256', secret).update(raw).digest('hex');
      if (sig.length !== expected.length || !crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(expected))) {
        res.status(401).json({ error: 'Invalid Meta webhook signature' });
        return;
      }
    }
    res.status(200).json({ status: 'received', note: 'Primary orchestration runs in n8n :5678' });
  });

  // Protected MCP endpoint (used by n8n workflow & AI Agent tools)
  app.post('/mcp', apiKeyAuth, createMcpRouterHandler(pool));

  // Protected REST API mirroring the 5 MCP tools
  app.get('/api/stores/nearby', apiKeyAuth, async (req: Request, res: Response) => {
    const lat = Number(req.query.lat);
    const lng = Number(req.query.lng);
    const radiusKm = req.query.radius_km ? Number(req.query.radius_km) : 1.0;
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
      res.status(400).json({ error: 'lat and lng query numbers are required' });
      return;
    }
    const stores = await searchNearbyStores(pool, { lat, lng, radius_km: radiusKm });
    res.json({ stores });
  });

  app.post('/api/products/search', apiKeyAuth, async (req: Request, res: Response) => {
    const { lat, lng, items, radius_km } = req.body || {};
    if (!Number.isFinite(Number(lat)) || !Number.isFinite(Number(lng))) {
      res.status(400).json({ error: 'lat and lng are required' });
      return;
    }
    const result = await searchProducts(pool, {
      lat: Number(lat),
      lng: Number(lng),
      items: Array.isArray(items) ? items : [],
      radius_km: radius_km !== undefined ? Number(radius_km) : 1.0,
    });
    res.json(result);
  });

  app.post('/api/orders', apiKeyAuth, async (req: Request, res: Response) => {
    try {
      const result = await createOrders(pool, req.body);
      res.status(result.ok ? 200 : 409).json(result);
    } catch (err) {
      res.status(500).json({ ok: false, status: 'error', message: err instanceof Error ? err.message : String(err) });
    }
  });

  app.post('/api/orders/:orderId/status', apiKeyAuth, async (req: Request, res: Response) => {
    const orderId = Array.isArray(req.params.orderId) ? req.params.orderId[0] : req.params.orderId;
    const { status, actor } = req.body || {};
    if (!status || typeof status !== 'string') {
      res.status(400).json({ error: 'status is required' });
      return;
    }
    const upd = await pool.query(
      `UPDATE master_orders SET overall_status = $2 WHERE order_id = $1 RETURNING order_id, overall_status`,
      [orderId, status],
    );
    if (upd.rows.length === 0) {
      res.status(404).json({ error: 'Order not found' });
      return;
    }
    await pool.query(
      `INSERT INTO order_audit_logs (master_order_id, event_type, actor, details)
       VALUES ($1, 'STATUS_UPDATED', $2, $3::jsonb)`,
      [orderId, String(actor || 'n8n'), JSON.stringify({ overall_status: status })],
    );
    res.json(upd.rows[0]);
  });

  app.patch('/api/deliveries/:subOrderId', apiKeyAuth, async (req: Request, res: Response) => {
    const subOrderId = Array.isArray(req.params.subOrderId) ? req.params.subOrderId[0] : req.params.subOrderId;
    const { dispatch_status, rider_name, eta_minutes } = req.body || {};
    const result = await updateDelivery(pool, {
      sub_order_id: subOrderId,
      dispatch_status: String(dispatch_status || 'Awaiting Dispatch'),
      rider_name,
      eta_minutes: eta_minutes !== undefined ? Number(eta_minutes) : undefined,
    });
    res.status(result.ok ? 200 : 404).json(result);
  });

  app.get('/api/reports', apiKeyAuth, async (req: Request, res: Response) => {
    const storeId = typeof req.query.store_id === 'string' ? req.query.store_id : undefined;
    const result = await storeReports(pool, { store_id: storeId });
    res.json(result);
  });

  return app;
}
