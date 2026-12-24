import crypto from 'crypto';
import { DbPoolLike, DbQueryClient } from '../db';

export interface NearbyStore {
  store_id: string;
  store_name: string;
  owner_phone: string;
  address: string;
  lat: number;
  lng: number;
  distance_km: number;
  service_radius_km: number;
  min_order_amount: number;
}

export interface RequestedItem {
  name: string;
  qty: number;
  unit?: string;
}

export interface MatchedProduct {
  requested_name: string;
  product_id: string;
  product_name: string;
  unit: string;
  qty: number;
  unit_price: number;
  line_total: number;
  stock_qty: number;
}

export interface StoreBasket {
  store_id: string;
  store_name: string;
  owner_phone: string;
  distance_km: number;
  min_order_amount: number;
  matched_items: MatchedProduct[];
  missing_items: string[];
  subtotal: number;
  meets_minimum: boolean;
  shortfall: number;
}

export interface SearchProductsResult {
  empty_items: boolean;
  radius_km: number;
  nearby_store_count: number;
  stores: StoreBasket[];
  recommended_stores: StoreBasket[];
  split_required: boolean;
  all_matched: boolean;
  every_store_meets_minimum: boolean;
  grand_total: number;
  not_found: string[];
  alternatives: Array<{ store_id: string; store_name: string; product_id: string; product_name: string; price: number }>;
}

export interface CreateOrderStoreInput {
  store_id: string;
  items: Array<{
    product_id: string;
    qty: number;
    expected_unit_price?: number;
  }>;
}

export interface CreateOrdersInput {
  request_key: string;
  customer_phone: string;
  customer_language?: string;
  delivery_address?: string;
  delivery_lat?: number | null;
  delivery_lng?: number | null;
  delivery_type?: string;
  stores: CreateOrderStoreInput[];
}

export interface OrderCreationResult {
  ok: boolean;
  status: 'created' | 'duplicate' | 'stock_changed' | 'price_changed' | 'below_minimum' | 'error';
  duplicate?: boolean;
  master_order_id?: string;
  grand_total?: number;
  delivery_fee?: number;
  payment_method?: string;
  sub_orders?: Array<{
    sub_order_id: string;
    store_id: string;
    store_name: string;
    owner_phone: string;
    subtotal: number;
    items: Array<{ product_id: string; product_name: string; qty: number; unit_price: number; line_total: number }>;
  }>;
  out_of_stock?: Array<{ store_id: string; product_id: string; product_name?: string; requested_qty: number; available_qty: number }>;
  updated_stores?: StoreBasket[];
  new_grand_total?: number;
  shortfalls?: Array<{ store_id: string; store_name: string; subtotal: number; min_order_amount: number }>;
  message?: string;
}

function normalizeToken(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function scoreMatch(query: string, candidateName: string, aliases: string[]): number {
  const q = normalizeToken(query);
  if (!q) return 0;

  const cand = normalizeToken(candidateName);
  const normAliases = (aliases || []).map(normalizeToken).filter(Boolean);

  if (cand === q || normAliases.includes(q)) return 100;
  if (cand.includes(q) || q.includes(cand)) return 85;
  for (const al of normAliases) {
    if (al === q) return 98;
    if (al.includes(q) || q.includes(al)) return 80;
  }

  const qWords = q.split(' ').filter((w) => w.length >= 2);
  if (qWords.length === 0) return 0;

  const haystack = `${cand} ${normAliases.join(' ')}`;
  let hits = 0;
  for (const w of qWords) {
    if (haystack.includes(w)) hits += 1;
  }
  if (hits === 0) return 0;
  return Math.round((hits / qWords.length) * 70);
}

export async function searchNearbyStores(
  db: DbQueryClient,
  params: { lat: number; lng: number; radius_km?: number },
): Promise<NearbyStore[]> {
  const radiusKm = params.radius_km ?? 1.0;
  const sql = `
    SELECT store_id, store_name, owner_phone, COALESCE(address, '') AS address,
           lat, lng, service_radius_km, min_order_amount::double precision AS min_order_amount,
           distance_km::double precision AS distance_km
    FROM (
        SELECT id AS store_id, name AS store_name, owner_phone, address,
               lat, lng, service_radius_km, min_order_amount,
               ROUND(CAST(
                   6371 * acos(
                       LEAST(1.0, GREATEST(-1.0,
                           cos(radians($1)) * cos(radians(lat)) *
                           cos(radians(lng) - radians($2)) +
                           sin(radians($1)) * sin(radians(lat))
                       ))
                   ) AS numeric
               ), 2) AS distance_km
        FROM stores
        WHERE is_active = true
    ) AS sub
    WHERE distance_km <= LEAST(service_radius_km, $3)
    ORDER BY distance_km ASC, store_id ASC
  `;
  const result = await db.query<NearbyStore>(sql, [params.lat, params.lng, radiusKm]);
  return result.rows.map((r) => ({
    ...r,
    lat: Number(r.lat),
    lng: Number(r.lng),
    distance_km: Number(r.distance_km),
    service_radius_km: Number(r.service_radius_km),
    min_order_amount: Number(r.min_order_amount),
  }));
}

interface InventoryRow {
  store_id: string;
  store_name: string;
  owner_phone: string;
  distance_km: number;
  min_order_amount: number;
  product_id: string;
  product_name: string;
  aliases: string[];
  unit: string;
  price: number;
  stock_qty: number;
}

export async function searchProducts(
  db: DbQueryClient,
  params: { lat: number; lng: number; items: RequestedItem[]; radius_km?: number },
): Promise<SearchProductsResult> {
  const radiusKm = params.radius_km ?? 1.0;
  const cleanItems = (params.items || [])
    .map((i) => ({ name: String(i?.name || '').trim(), qty: Math.max(1, Math.round(Number(i?.qty || 1))), unit: i?.unit }))
    .filter((i) => i.name.length > 0);

  // Guide Section 15 fix: treat empty items list cleanly as no list
  if (cleanItems.length === 0) {
    return {
      empty_items: true,
      radius_km: radiusKm,
      nearby_store_count: 0,
      stores: [],
      recommended_stores: [],
      split_required: false,
      all_matched: false,
      every_store_meets_minimum: false,
      grand_total: 0,
      not_found: [],
      alternatives: [],
    };
  }

  const nearbyStores = await searchNearbyStores(db, { lat: params.lat, lng: params.lng, radius_km: radiusKm });
  if (nearbyStores.length === 0) {
    return {
      empty_items: false,
      radius_km: radiusKm,
      nearby_store_count: 0,
      stores: [],
      recommended_stores: [],
      split_required: false,
      all_matched: false,
      every_store_meets_minimum: false,
      grand_total: 0,
      not_found: cleanItems.map((i) => i.name),
      alternatives: [],
    };
  }

  const storeIds = nearbyStores.map((s) => s.store_id);
  const invRes = await db.query<{
    store_id: string;
    product_id: string;
    product_name: string;
    aliases: string[];
    unit: string;
    price: string | number;
    stock_qty: number;
  }>(
    `SELECT sp.store_id, p.id AS product_id, p.name AS product_name,
            p.aliases, p.unit, sp.price, sp.stock_qty
     FROM store_products sp
     JOIN products p ON p.id = sp.product_id
     WHERE sp.store_id = ANY($1::text[])
       AND sp.is_available = true
       AND p.is_active = true
       AND sp.stock_qty > 0
     ORDER BY sp.store_id, p.id`,
    [storeIds],
  );

  const storeMap = new Map(nearbyStores.map((s) => [s.store_id, s]));
  const invByStore = new Map<string, InventoryRow[]>();
  for (const s of nearbyStores) invByStore.set(s.store_id, []);

  for (const row of invRes.rows) {
    const store = storeMap.get(row.store_id);
    if (!store) continue;
    invByStore.get(row.store_id)?.push({
      store_id: row.store_id,
      store_name: store.store_name,
      owner_phone: store.owner_phone,
      distance_km: store.distance_km,
      min_order_amount: store.min_order_amount,
      product_id: row.product_id,
      product_name: row.product_name,
      aliases: Array.isArray(row.aliases) ? row.aliases : [],
      unit: row.unit,
      price: Number(row.price),
      stock_qty: Number(row.stock_qty),
    });
  }

  // Evaluate each store independently
  const baskets: StoreBasket[] = [];
  for (const store of nearbyStores) {
    const inv = invByStore.get(store.store_id) || [];
    const matched: MatchedProduct[] = [];
    const missing: string[] = [];

    for (const reqItem of cleanItems) {
      let best: { row: InventoryRow; score: number } | null = null;
      for (const row of inv) {
        if (row.stock_qty < reqItem.qty) continue;
        const sc = scoreMatch(reqItem.name, row.product_name, row.aliases);
        if (sc >= 45 && (!best || sc > best.score || (sc === best.score && row.price < best.row.price))) {
          best = { row, score: sc };
        }
      }
      if (best) {
        const lineTotal = Math.round(best.row.price * reqItem.qty * 100) / 100;
        matched.push({
          requested_name: reqItem.name,
          product_id: best.row.product_id,
          product_name: best.row.product_name,
          unit: best.row.unit,
          qty: reqItem.qty,
          unit_price: best.row.price,
          line_total: lineTotal,
          stock_qty: best.row.stock_qty,
        });
      } else {
        missing.push(reqItem.name);
      }
    }

    if (matched.length > 0) {
      const subtotal = Math.round(matched.reduce((acc, m) => acc + m.line_total, 0) * 100) / 100;
      const meetsMin = subtotal >= store.min_order_amount;
      baskets.push({
        store_id: store.store_id,
        store_name: store.store_name,
        owner_phone: store.owner_phone,
        distance_km: store.distance_km,
        min_order_amount: store.min_order_amount,
        matched_items: matched,
        missing_items: missing,
        subtotal,
        meets_minimum: meetsMin,
        shortfall: meetsMin ? 0 : Math.round((store.min_order_amount - subtotal) * 100) / 100,
      });
    }
  }

  // Guide rule: "One shop if it has everything, otherwise split"
  const fullSingleStores = baskets
    .filter((b) => b.missing_items.length === 0)
    .sort((a, b) => a.distance_km - b.distance_km || a.subtotal - b.subtotal);

  let recommended: StoreBasket[] = [];
  let splitRequired = false;
  let notFound: string[] = [];

  if (fullSingleStores.length > 0) {
    recommended = [fullSingleStores[0]];
  } else {
    // Split each requested item to the nearest nearby store that stocks it
    splitRequired = baskets.length > 1;
    const perStoreItems = new Map<string, MatchedProduct[]>();

    for (const reqItem of cleanItems) {
      let chosen: { store: NearbyStore; row: InventoryRow; score: number } | null = null;
      for (const store of nearbyStores) {
        const inv = invByStore.get(store.store_id) || [];
        for (const row of inv) {
          if (row.stock_qty < reqItem.qty) continue;
          const sc = scoreMatch(reqItem.name, row.product_name, row.aliases);
          if (
            sc >= 45 &&
            (!chosen ||
              sc > chosen.score ||
              (sc === chosen.score && store.distance_km < chosen.store.distance_km))
          ) {
            chosen = { store, row, score: sc };
          }
        }
      }
      if (chosen) {
        const list = perStoreItems.get(chosen.store.store_id) || [];
        list.push({
          requested_name: reqItem.name,
          product_id: chosen.row.product_id,
          product_name: chosen.row.product_name,
          unit: chosen.row.unit,
          qty: reqItem.qty,
          unit_price: chosen.row.price,
          line_total: Math.round(chosen.row.price * reqItem.qty * 100) / 100,
          stock_qty: chosen.row.stock_qty,
        });
        perStoreItems.set(chosen.store.store_id, list);
      } else {
        notFound.push(reqItem.name);
      }
    }

    for (const [storeId, items] of perStoreItems.entries()) {
      const store = storeMap.get(storeId)!;
      const subtotal = Math.round(items.reduce((s, i) => s + i.line_total, 0) * 100) / 100;
      const meetsMin = subtotal >= store.min_order_amount;
      recommended.push({
        store_id: store.store_id,
        store_name: store.store_name,
        owner_phone: store.owner_phone,
        distance_km: store.distance_km,
        min_order_amount: store.min_order_amount,
        matched_items: items,
        missing_items: [],
        subtotal,
        meets_minimum: meetsMin,
        shortfall: meetsMin ? 0 : Math.round((store.min_order_amount - subtotal) * 100) / 100,
      });
    }
    splitRequired = recommended.length > 1;
  }

  const grandTotal = Math.round(recommended.reduce((s, b) => s + b.subtotal, 0) * 100) / 100;
  const everyStoreMeetsMin = recommended.length > 0 && recommended.every((b) => b.meets_minimum);

  // Suggest up to 5 affordable top-up alternatives from the nearest store
  const firstInv = invByStore.get(nearbyStores[0].store_id) || [];
  const alternatives = firstInv.slice(0, 5).map((r) => ({
    store_id: r.store_id,
    store_name: r.store_name,
    product_id: r.product_id,
    product_name: r.product_name,
    price: r.price,
  }));

  return {
    empty_items: false,
    radius_km: radiusKm,
    nearby_store_count: nearbyStores.length,
    stores: baskets,
    recommended_stores: recommended,
    split_required: splitRequired,
    all_matched: notFound.length === 0 && recommended.length > 0,
    every_store_meets_minimum: everyStoreMeetsMin,
    grand_total: grandTotal,
    not_found: notFound,
    alternatives,
  };
}

function generateMasterOrderId(): string {
  const suffix = crypto.randomBytes(2).toString('hex').toUpperCase();
  return `M-${Date.now()}-${suffix}`;
}

export async function createOrders(
  pool: DbPoolLike,
  input: CreateOrdersInput,
): Promise<OrderCreationResult> {
  if (!input.stores || input.stores.length === 0) {
    return { ok: false, status: 'error', message: 'At least one store basket is required' };
  }

  const client = await pool.connect();
  try {
    await client.query('BEGIN');

    // 1. Idempotency / duplicate check using WhatsApp message ID (request_key)
    const dedupCheck = await client.query<{
      master_order_id: string;
      response_payload: OrderCreationResult;
    }>(
      `SELECT master_order_id, response_payload FROM request_deduplication WHERE request_key = $1`,
      [input.request_key],
    );
    if (dedupCheck.rows.length > 0) {
      await client.query('ROLLBACK');
      const prev = dedupCheck.rows[0].response_payload;
      return {
        ...prev,
        ok: true,
        status: 'duplicate',
        duplicate: true,
        master_order_id: dedupCheck.rows[0].master_order_id,
      };
    }

    // 2. Lock live store_products rows deterministically (sorted by store_id, product_id)
    const requestedPairs: Array<{ store_id: string; product_id: string; qty: number; expected_unit_price?: number }> = [];
    for (const s of input.stores) {
      for (const item of s.items) {
        requestedPairs.push({
          store_id: s.store_id,
          product_id: item.product_id,
          qty: Math.max(1, Math.round(item.qty)),
          expected_unit_price: item.expected_unit_price,
        });
      }
    }
    requestedPairs.sort((a, b) => a.store_id.localeCompare(b.store_id) || a.product_id.localeCompare(b.product_id));

    const outOfStock: NonNullable<OrderCreationResult['out_of_stock']> = [];
    let priceChanged = false;
    const liveData = new Map<
      string,
      { store_name: string; owner_phone: string; min_order: number; product_name: string; price: number; stock_qty: number }
    >();

    for (const pair of requestedPairs) {
      const rowRes = await client.query<{
        store_name: string;
        owner_phone: string;
        min_order_amount: string | number;
        product_name: string;
        price: string | number;
        stock_qty: number;
        is_available: boolean;
        store_active: boolean;
      }>(
        `SELECT s.name AS store_name, s.owner_phone, s.min_order_amount,
                p.name AS product_name, sp.price, sp.stock_qty, sp.is_available, s.is_active AS store_active
         FROM store_products sp
         JOIN stores s ON s.id = sp.store_id
         JOIN products p ON p.id = sp.product_id
         WHERE sp.store_id = $1 AND sp.product_id = $2
         FOR UPDATE OF sp`,
        [pair.store_id, pair.product_id],
      );

      if (rowRes.rows.length === 0) {
        outOfStock.push({ store_id: pair.store_id, product_id: pair.product_id, requested_qty: pair.qty, available_qty: 0 });
        continue;
      }

      const r = rowRes.rows[0];
      const livePrice = Number(r.price);
      if (!r.store_active || !r.is_available || r.stock_qty < pair.qty) {
        outOfStock.push({
          store_id: pair.store_id,
          product_id: pair.product_id,
          product_name: r.product_name,
          requested_qty: pair.qty,
          available_qty: r.is_available ? r.stock_qty : 0,
        });
        continue;
      }

      if (pair.expected_unit_price !== undefined && Math.abs(livePrice - Number(pair.expected_unit_price)) > 0.01) {
        priceChanged = true;
      }

      liveData.set(`${pair.store_id}:${pair.product_id}`, {
        store_name: r.store_name,
        owner_phone: r.owner_phone,
        min_order: Number(r.min_order_amount),
        product_name: r.product_name,
        price: livePrice,
        stock_qty: r.stock_qty,
      });
    }

    if (outOfStock.length > 0) {
      await client.query('ROLLBACK');
      return { ok: false, status: 'stock_changed', out_of_stock: outOfStock };
    }

    // Recompute per-store baskets with live prices
    const computedStores: NonNullable<OrderCreationResult['sub_orders']> = [];
    const shortfalls: NonNullable<OrderCreationResult['shortfalls']> = [];
    const updatedBaskets: StoreBasket[] = [];
    const masterOrderId = generateMasterOrderId();

    input.stores.forEach((storeIn, idx) => {
      const subOrderId = `${masterOrderId}-S${String(idx + 1).padStart(3, '0')}`;
      let subtotal = 0;
      let storeName = storeIn.store_id;
      let ownerPhone = '';
      let minOrder = 100;

      const items = storeIn.items.map((it) => {
        const live = liveData.get(`${storeIn.store_id}:${it.product_id}`)!;
        storeName = live.store_name;
        ownerPhone = live.owner_phone;
        minOrder = live.min_order;
        const qty = Math.max(1, Math.round(it.qty));
        const lineTotal = Math.round(live.price * qty * 100) / 100;
        subtotal = Math.round((subtotal + lineTotal) * 100) / 100;
        return {
          product_id: it.product_id,
          product_name: live.product_name,
          qty,
          unit_price: live.price,
          line_total: lineTotal,
        };
      });

      if (subtotal < minOrder) {
        shortfalls.push({ store_id: storeIn.store_id, store_name: storeName, subtotal, min_order_amount: minOrder });
      }
      updatedBaskets.push({
        store_id: storeIn.store_id,
        store_name: storeName,
        owner_phone: ownerPhone,
        distance_km: 0,
        min_order_amount: minOrder,
        matched_items: items.map((x) => ({
          requested_name: x.product_name,
          product_id: x.product_id,
          product_name: x.product_name,
          unit: 'unit',
          qty: x.qty,
          unit_price: x.unit_price,
          line_total: x.line_total,
          stock_qty: 99,
        })),
        missing_items: [],
        subtotal,
        meets_minimum: subtotal >= minOrder,
        shortfall: subtotal >= minOrder ? 0 : Math.round((minOrder - subtotal) * 100) / 100,
      });

      computedStores.push({
        sub_order_id: subOrderId,
        store_id: storeIn.store_id,
        store_name: storeName,
        owner_phone: ownerPhone,
        subtotal,
        items,
      });
    });

    const grandTotal = Math.round(computedStores.reduce((s, st) => s + st.subtotal, 0) * 100) / 100;

    if (priceChanged) {
      await client.query('ROLLBACK');
      return {
        ok: false,
        status: 'price_changed',
        updated_stores: updatedBaskets,
        new_grand_total: grandTotal,
      };
    }

    if (shortfalls.length > 0) {
      await client.query('ROLLBACK');
      return { ok: false, status: 'below_minimum', shortfalls };
    }

    // 3. Upsert customer & write master_orders, store_sub_orders, order_items, delivery_queue, stock, dedup, audit
    const custRes = await client.query<{ id: number }>(
      `INSERT INTO customers (phone, preferred_language, saved_address, lat, lng)
       VALUES ($1, $2, $3, $4, $5)
       ON CONFLICT (phone) DO UPDATE SET
         preferred_language = COALESCE($2, customers.preferred_language),
         saved_address = COALESCE($3, customers.saved_address),
         lat = COALESCE($4, customers.lat),
         lng = COALESCE($5, customers.lng)
       RETURNING id`,
      [
        input.customer_phone,
        input.customer_language || 'English',
        input.delivery_address || null,
        input.delivery_lat ?? null,
        input.delivery_lng ?? null,
      ],
    );
    const customerId = custRes.rows[0].id;

    await client.query(
      `INSERT INTO master_orders
         (order_id, customer_id, customer_phone, delivery_address, delivery_lat, delivery_lng,
          delivery_type, payment_method, delivery_fee, grand_total, overall_status, language)
       VALUES ($1, $2, $3, $4, $5, $6, $7, 'COD', 0.00, $8, 'Pending', $9)`,
      [
        masterOrderId,
        customerId,
        input.customer_phone,
        input.delivery_address || 'Pinned WhatsApp location',
        input.delivery_lat ?? null,
        input.delivery_lng ?? null,
        input.delivery_type || 'pin',
        grandTotal,
        input.customer_language || 'English',
      ],
    );

    for (const sub of computedStores) {
      await client.query(
        `INSERT INTO store_sub_orders (sub_order_id, master_order_id, store_id, subtotal, status)
         VALUES ($1, $2, $3, $4, 'Pending')`,
        [sub.sub_order_id, masterOrderId, sub.store_id, sub.subtotal],
      );

      for (const item of sub.items) {
        await client.query(
          `INSERT INTO order_items
             (master_order_id, sub_order_id, product_id, product_name, qty, unit_price, line_total)
           VALUES ($1, $2, $3, $4, $5, $6, $7)`,
          [masterOrderId, sub.sub_order_id, item.product_id, item.product_name, item.qty, item.unit_price, item.line_total],
        );

        await client.query(
          `UPDATE store_products SET stock_qty = stock_qty - $1
           WHERE store_id = $2 AND product_id = $3`,
          [item.qty, sub.store_id, item.product_id],
        );
      }

      await client.query(
        `INSERT INTO delivery_queue (sub_order_id, store_id, dispatch_status, eta_minutes, cash_to_collect)
         VALUES ($1, $2, 'Awaiting Dispatch', 25, $3)`,
        [sub.sub_order_id, sub.store_id, sub.subtotal],
      );
    }

    const payload: OrderCreationResult = {
      ok: true,
      status: 'created',
      duplicate: false,
      master_order_id: masterOrderId,
      grand_total: grandTotal,
      delivery_fee: 0,
      payment_method: 'COD',
      sub_orders: computedStores,
    };

    await client.query(
      `INSERT INTO request_deduplication (request_key, customer_phone, master_order_id, response_payload)
       VALUES ($1, $2, $3, $4::jsonb)`,
      [input.request_key, input.customer_phone, masterOrderId, JSON.stringify(payload)],
    );

    await client.query(
      `INSERT INTO order_audit_logs (master_order_id, event_type, actor, details)
       VALUES ($1, 'ORDER_CREATED', 'kirana_app', $2::jsonb)`,
      [masterOrderId, JSON.stringify({ request_key: input.request_key, grand_total: grandTotal, stores: computedStores.length })],
    );

    await client.query('COMMIT');
    return payload;
  } catch (err) {
    await client.query('ROLLBACK');
    throw err;
  } finally {
    client.release();
  }
}

export async function updateDelivery(
  db: DbQueryClient,
  params: { sub_order_id: string; dispatch_status: string; rider_name?: string; eta_minutes?: number },
): Promise<{
  ok: boolean;
  sub_order_id: string;
  dispatch_status: string;
  master_order_id?: string;
}> {
  const res = await db.query<{ sub_order_id: string; store_id: string; master_order_id: string }>(
    `UPDATE delivery_queue dq
     SET dispatch_status = $2,
         rider_name = COALESCE($3, dq.rider_name),
         eta_minutes = COALESCE($4, dq.eta_minutes)
     FROM store_sub_orders sso
     WHERE dq.sub_order_id = $1 AND sso.sub_order_id = dq.sub_order_id
     RETURNING dq.sub_order_id, dq.store_id, sso.master_order_id`,
    [params.sub_order_id, params.dispatch_status, params.rider_name ?? null, params.eta_minutes ?? null],
  );

  if (res.rows.length === 0) {
    return { ok: false, sub_order_id: params.sub_order_id, dispatch_status: params.dispatch_status };
  }

  const row = res.rows[0];
  await db.query(
    `UPDATE store_sub_orders SET status = $2 WHERE sub_order_id = $1`,
    [params.sub_order_id, params.dispatch_status],
  );

  await db.query(
    `INSERT INTO order_audit_logs (master_order_id, sub_order_id, event_type, actor, details)
     VALUES ($1, $2, 'DELIVERY_UPDATED', 'kirana_app', $3::jsonb)`,
    [row.master_order_id, row.sub_order_id, JSON.stringify({ dispatch_status: params.dispatch_status, rider_name: params.rider_name, eta_minutes: params.eta_minutes })],
  );

  return {
    ok: true,
    sub_order_id: row.sub_order_id,
    dispatch_status: params.dispatch_status,
    master_order_id: row.master_order_id,
  };
}

export async function storeReports(
  db: DbQueryClient,
  params: { store_id?: string } = {},
): Promise<{
  stores: Array<{
    store_id: string;
    store_name: string;
    total_sub_orders: number;
    cash_expected: number;
    delivered_value: number;
    waiting_dispatches: number;
    low_stock_products: Array<{ product_id: string; product_name: string; stock_qty: number }>;
  }>;
}> {
  const summarySql = params.store_id
    ? `SELECT store_id, store_name, total_sub_orders::int, cash_expected::double precision,
              delivered_value::double precision, waiting_dispatches::int
       FROM v_store_order_summary WHERE store_id = $1 ORDER BY store_id`
    : `SELECT store_id, store_name, total_sub_orders::int, cash_expected::double precision,
              delivered_value::double precision, waiting_dispatches::int
       FROM v_store_order_summary ORDER BY store_id`;

  const summaryRes = await db.query<{
    store_id: string;
    store_name: string;
    total_sub_orders: number;
    cash_expected: number;
    delivered_value: number;
    waiting_dispatches: number;
  }>(summarySql, params.store_id ? [params.store_id] : []);

  const lowStockSql = params.store_id
    ? `SELECT sp.store_id, p.id AS product_id, p.name AS product_name, sp.stock_qty
       FROM store_products sp JOIN products p ON p.id = sp.product_id
       WHERE sp.stock_qty <= 5 AND sp.store_id = $1 ORDER BY sp.stock_qty ASC`
    : `SELECT sp.store_id, p.id AS product_id, p.name AS product_name, sp.stock_qty
       FROM store_products sp JOIN products p ON p.id = sp.product_id
       WHERE sp.stock_qty <= 5 ORDER BY sp.store_id, sp.stock_qty ASC`;

  const lowStockRes = await db.query<{
    store_id: string;
    product_id: string;
    product_name: string;
    stock_qty: number;
  }>(lowStockSql, params.store_id ? [params.store_id] : []);

  const lowByStore = new Map<string, Array<{ product_id: string; product_name: string; stock_qty: number }>>();
  for (const row of lowStockRes.rows) {
    const arr = lowByStore.get(row.store_id) || [];
    arr.push({ product_id: row.product_id, product_name: row.product_name, stock_qty: Number(row.stock_qty) });
    lowByStore.set(row.store_id, arr);
  }

  return {
    stores: summaryRes.rows.map((s) => ({
      ...s,
      total_sub_orders: Number(s.total_sub_orders),
      cash_expected: Number(s.cash_expected),
      delivered_value: Number(s.delivered_value),
      waiting_dispatches: Number(s.waiting_dispatches),
      low_stock_products: lowByStore.get(s.store_id) || [],
    })),
  };
}
