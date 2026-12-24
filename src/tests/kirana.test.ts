import assert from 'node:assert/strict';
import test from 'node:test';
import { PoolClient, QueryResult, QueryResultRow } from 'pg';
import { createApp } from '../app';
import { DbPoolLike } from '../db';
import { createOrders, searchProducts } from '../services/kiranaService';

function makeMockPool(handler: (sql: string, params?: unknown[]) => unknown[]): DbPoolLike {
  const clientObj = {
    async query<T extends QueryResultRow = QueryResultRow>(text: string, params?: unknown[]): Promise<QueryResult<T>> {
      const rows = handler(text, params) as T[];
      return { rows, rowCount: rows.length, command: 'SELECT', oid: 0, fields: [] };
    },
    release() {},
  } as unknown as PoolClient;

  return {
    async query<T extends QueryResultRow = QueryResultRow>(text: string, params?: unknown[]): Promise<QueryResult<T>> {
      const rows = handler(text, params) as T[];
      return { rows, rowCount: rows.length, command: 'SELECT', oid: 0, fields: [] };
    },
    async connect(): Promise<PoolClient> {
      return clientObj;
    },
    async end(): Promise<void> {},
  };
}

test('searchProducts treats empty items array as no list (Section 15 requirement)', async () => {
  let queried = false;
  const pool = makeMockPool(() => {
    queried = true;
    return [];
  });
  const res = await searchProducts(pool, { lat: 17.4485, lng: 78.3915, items: [] });
  assert.equal(res.empty_items, true);
  assert.equal(res.stores.length, 0);
  assert.equal(queried, false);
});

test('searchProducts picks Balaji Kirana as single shop with INR 137 total (Guide Section 1 example)', async () => {
  const pool = makeMockPool((sql) => {
    if (sql.includes('FROM stores')) {
      return [
        {
          store_id: 'STORE001',
          store_name: 'Sri Lakshmi Kirana',
          owner_phone: '919876543201',
          address: 'Madhapur',
          lat: 17.4512,
          lng: 78.3915,
          service_radius_km: 1.0,
          min_order_amount: 100,
          distance_km: 0.3,
        },
        {
          store_id: 'STORE003',
          store_name: 'Balaji Kirana',
          owner_phone: '919876543210',
          address: 'Madhapur',
          lat: 17.4523,
          lng: 78.3915,
          service_radius_km: 1.0,
          min_order_amount: 100,
          distance_km: 0.42,
        },
      ];
    }
    if (sql.includes('FROM store_products')) {
      return [
        { store_id: 'STORE001', product_id: 'P024', product_name: 'Tata Salt', aliases: ['salt'], unit: 'kg', price: 30, stock_qty: 20 },
        { store_id: 'STORE003', product_id: 'P024', product_name: 'Tata Salt', aliases: ['salt'], unit: 'kg', price: 32, stock_qty: 50 },
        { store_id: 'STORE003', product_id: 'P022', product_name: 'Heritage Milk', aliases: ['milk'], unit: 'litre', price: 60, stock_qty: 40 },
        { store_id: 'STORE003', product_id: 'P023', product_name: 'White Bread', aliases: ['bread'], unit: 'loaf', price: 45, stock_qty: 30 },
      ];
    }
    return [];
  });

  const res = await searchProducts(pool, {
    lat: 17.4485,
    lng: 78.3915,
    items: [
      { name: 'Tata salt', qty: 1 },
      { name: 'milk', qty: 1 },
      { name: 'white bread', qty: 1 },
    ],
  });

  assert.equal(res.empty_items, false);
  assert.equal(res.all_matched, true);
  assert.equal(res.split_required, false);
  assert.equal(res.recommended_stores.length, 1);
  assert.equal(res.recommended_stores[0].store_id, 'STORE003');
  assert.equal(res.grand_total, 137);
  assert.equal(res.every_store_meets_minimum, true);
});

test('createOrders detects duplicate request_key and returns duplicate response without inserting twice', async () => {
  const pool = makeMockPool((sql) => {
    if (sql.includes('FROM request_deduplication')) {
      return [
        {
          master_order_id: 'M-1797265444568',
          response_payload: {
            ok: true,
            status: 'created',
            master_order_id: 'M-1797265444568',
            grand_total: 137,
          },
        },
      ];
    }
    return [];
  });

  const res = await createOrders(pool, {
    request_key: 'wamid.duplicate.1',
    customer_phone: '919999999999',
    stores: [{ store_id: 'STORE003', items: [{ product_id: 'P024', qty: 1 }] }],
  });

  assert.equal(res.ok, true);
  assert.equal(res.status, 'duplicate');
  assert.equal(res.duplicate, true);
  assert.equal(res.master_order_id, 'M-1797265444568');
});

test('createOrders rolls back and signals price_changed if live DB price changed since summary', async () => {
  const pool = makeMockPool((sql) => {
    if (sql.includes('FOR UPDATE OF sp')) {
      return [
        {
          store_name: 'Balaji Kirana',
          owner_phone: '919876543210',
          min_order_amount: 100,
          product_name: 'Tata Salt',
          price: 38,
          stock_qty: 20,
          is_available: true,
          store_active: true,
        },
      ];
    }
    return [];
  });

  const res = await createOrders(pool, {
    request_key: 'wamid.price.changed',
    customer_phone: '919999999999',
    stores: [{ store_id: 'STORE003', items: [{ product_id: 'P024', qty: 3, expected_unit_price: 32 }] }],
  });

  assert.equal(res.ok, false);
  assert.equal(res.status, 'price_changed');
  assert.equal(res.new_grand_total, 114);
});

test('HTTP /mcp enforces x-api-key and lists all 5 MCP tools', async () => {
  process.env.BACKEND_API_KEY = 'secret-test-key';
  const pool = makeMockPool(() => []);
  const app = createApp(pool);
  const server = app.listen(0);
  const addr = server.address() as { port: number };
  const baseUrl = `http://127.0.0.1:${addr.port}`;

  try {
    const unauth = await fetch(`${baseUrl}/mcp`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }),
    });
    assert.equal(unauth.status, 401);

    const authRes = await fetch(`${baseUrl}/mcp`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-api-key': 'secret-test-key' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/list' }),
    });
    assert.equal(authRes.status, 200);
    const json = (await authRes.json()) as { result: { tools: Array<{ name: string }> } };
    const names = json.result.tools.map((t) => t.name);
    assert.deepEqual(names, ['search_nearby_stores', 'search_products', 'create_orders', 'update_delivery', 'store_reports']);
  } finally {
    delete process.env.BACKEND_API_KEY;
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});
