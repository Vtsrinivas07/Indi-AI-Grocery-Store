import { Request, Response } from 'express';
import { z } from 'zod';
import { DbPoolLike } from '../db';
import {
  createOrders,
  searchNearbyStores,
  searchProducts,
  storeReports,
  updateDelivery,
} from '../services/kiranaService';

const nearbyStoresSchema = z.object({
  lat: z.coerce.number().min(-90).max(90),
  lng: z.coerce.number().min(-180).max(180),
  radius_km: z.coerce.number().positive().max(25).optional(),
});

const searchProductsSchema = z.object({
  lat: z.coerce.number().min(-90).max(90),
  lng: z.coerce.number().min(-180).max(180),
  radius_km: z.coerce.number().positive().max(25).optional(),
  items: z
    .array(
      z.object({
        name: z.string(),
        qty: z.coerce.number().positive().default(1),
        unit: z.string().optional(),
      }),
    )
    .default([]),
});

const createOrdersSchema = z.object({
  request_key: z.string().min(1),
  customer_phone: z.string().min(5),
  customer_language: z.string().optional(),
  delivery_address: z.string().optional(),
  delivery_lat: z.number().nullable().optional(),
  delivery_lng: z.number().nullable().optional(),
  delivery_type: z.string().optional(),
  stores: z
    .array(
      z.object({
        store_id: z.string().min(1),
        items: z
          .array(
            z.object({
              product_id: z.string().min(1),
              qty: z.coerce.number().int().positive(),
              expected_unit_price: z.coerce.number().nonnegative().optional(),
            }),
          )
          .min(1),
      }),
    )
    .min(1),
});

const updateDeliverySchema = z.object({
  sub_order_id: z.string().min(1),
  dispatch_status: z.enum(['Awaiting Dispatch', 'Dispatched', 'Delivered', 'Cancelled']),
  rider_name: z.string().optional(),
  eta_minutes: z.coerce.number().int().positive().optional(),
});

const storeReportsSchema = z.object({
  store_id: z.string().optional(),
});

export const MCP_TOOL_DEFINITIONS = [
  {
    name: 'search_nearby_stores',
    description: 'Given a map point (lat, lng), list active kirana shops within radius_km (default 1.0 km).',
    inputSchema: {
      type: 'object',
      properties: {
        lat: { type: 'number', description: 'Customer latitude' },
        lng: { type: 'number', description: 'Customer longitude' },
        radius_km: { type: 'number', description: 'Search radius in km (default 1.0)' },
      },
      required: ['lat', 'lng'],
    },
  },
  {
    name: 'search_products',
    description:
      'Match requested items against nearby stores within 1 km, returning one basket per store, alternatives, and minimum-order checks.',
    inputSchema: {
      type: 'object',
      properties: {
        lat: { type: 'number' },
        lng: { type: 'number' },
        radius_km: { type: 'number' },
        items: {
          type: 'array',
          items: {
            type: 'object',
            properties: {
              name: { type: 'string' },
              qty: { type: 'number' },
              unit: { type: 'string' },
            },
            required: ['name'],
          },
        },
      },
      required: ['lat', 'lng', 'items'],
    },
  },
  {
    name: 'create_orders',
    description:
      'Create a COD order atomically in one transaction: master_orders, store_sub_orders, order_items, delivery_queue, stock decrement, audit log.',
    inputSchema: {
      type: 'object',
      properties: {
        request_key: { type: 'string', description: 'Idempotency key (WhatsApp message ID)' },
        customer_phone: { type: 'string' },
        customer_language: { type: 'string' },
        delivery_address: { type: 'string' },
        delivery_lat: { type: 'number' },
        delivery_lng: { type: 'number' },
        delivery_type: { type: 'string' },
        stores: {
          type: 'array',
          items: {
            type: 'object',
            properties: {
              store_id: { type: 'string' },
              items: {
                type: 'array',
                items: {
                  type: 'object',
                  properties: {
                    product_id: { type: 'string' },
                    qty: { type: 'integer' },
                    expected_unit_price: { type: 'number' },
                  },
                  required: ['product_id', 'qty'],
                },
              },
            },
            required: ['store_id', 'items'],
          },
        },
      },
      required: ['request_key', 'customer_phone', 'stores'],
    },
  },
  {
    name: 'update_delivery',
    description: 'Update a sub-order delivery status (Awaiting Dispatch, Dispatched, Delivered), rider name, and ETA.',
    inputSchema: {
      type: 'object',
      properties: {
        sub_order_id: { type: 'string' },
        dispatch_status: { type: 'string', enum: ['Awaiting Dispatch', 'Dispatched', 'Delivered', 'Cancelled'] },
        rider_name: { type: 'string' },
        eta_minutes: { type: 'integer' },
      },
      required: ['sub_order_id', 'dispatch_status'],
    },
  },
  {
    name: 'store_reports',
    description: 'Per shop metrics: order count, expected COD cash, delivered value, waiting dispatches, low-stock products.',
    inputSchema: {
      type: 'object',
      properties: {
        store_id: { type: 'string', description: 'Optional specific store ID' },
      },
    },
  },
];

export async function executeMcpTool(pool: DbPoolLike, toolName: string, args: unknown): Promise<unknown> {
  switch (toolName) {
    case 'search_nearby_stores':
      return searchNearbyStores(pool, nearbyStoresSchema.parse(args ?? {}));
    case 'search_products':
      return searchProducts(pool, searchProductsSchema.parse(args ?? {}));
    case 'create_orders':
      return createOrders(pool, createOrdersSchema.parse(args ?? {}));
    case 'update_delivery':
      return updateDelivery(pool, updateDeliverySchema.parse(args ?? {}));
    case 'store_reports':
      return storeReports(pool, storeReportsSchema.parse(args ?? {}));
    default:
      throw new Error(`Unknown MCP tool: ${toolName}`);
  }
}

export function createMcpRouterHandler(pool: DbPoolLike) {
  return async (req: Request, res: Response): Promise<void> => {
    const body = req.body;
    const id = body?.id ?? null;
    const method = body?.method;

    if (!body || body.jsonrpc !== '2.0' || typeof method !== 'string') {
      res.status(400).json({
        jsonrpc: '2.0',
        id,
        error: { code: -32600, message: 'Invalid JSON-RPC 2.0 request' },
      });
      return;
    }

    try {
      if (method === 'initialize') {
        res.json({
          jsonrpc: '2.0',
          id,
          result: {
            protocolVersion: '2024-11-05',
            capabilities: { tools: {} },
            serverInfo: { name: 'indi-ai-kirana-mcp', version: '1.0.0' },
          },
        });
        return;
      }

      if (method === 'notifications/initialized') {
        res.status(204).end();
        return;
      }

      if (method === 'tools/list') {
        res.json({ jsonrpc: '2.0', id, result: { tools: MCP_TOOL_DEFINITIONS } });
        return;
      }

      if (method === 'tools/call') {
        const toolName = body?.params?.name;
        const toolArgs = body?.params?.arguments ?? {};
        if (typeof toolName !== 'string') {
          res.status(400).json({
            jsonrpc: '2.0',
            id,
            error: { code: -32602, message: 'Missing params.name' },
          });
          return;
        }
        const data = await executeMcpTool(pool, toolName, toolArgs);
        res.json({
          jsonrpc: '2.0',
          id,
          result: {
            content: [{ type: 'text', text: JSON.stringify(data) }],
            structuredContent: data,
          },
        });
        return;
      }

      res.status(404).json({
        jsonrpc: '2.0',
        id,
        error: { code: -32601, message: `Method not found: ${method}` },
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      res.status(400).json({
        jsonrpc: '2.0',
        id,
        error: { code: -32602, message: msg },
      });
    }
  };
}
