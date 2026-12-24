import crypto from 'crypto';
import { NextFunction, Request, Response } from 'express';

function safeEqual(a: string, b: string): boolean {
  const bufA = Buffer.from(a, 'utf8');
  const bufB = Buffer.from(b, 'utf8');
  if (bufA.length !== bufB.length) {
    return false;
  }
  return crypto.timingSafeEqual(bufA, bufB);
}

/**
 * Enforces `x-api-key` shared-secret verification when BACKEND_API_KEY is set.
 * In production, refuses requests if BACKEND_API_KEY is unset unless
 * ALLOW_UNAUTH_LOCAL=true is explicitly opted in for local testing.
 */
export function apiKeyAuth(req: Request, res: Response, next: NextFunction): void {
  const expected = process.env.BACKEND_API_KEY || '';
  if (!expected) {
    if (process.env.NODE_ENV === 'production' && process.env.ALLOW_UNAUTH_LOCAL !== 'true') {
      res.status(503).json({ error: 'BACKEND_API_KEY is not configured' });
      return;
    }
    next();
    return;
  }

  const provided = req.header('x-api-key') || '';
  if (!provided || !safeEqual(provided, expected)) {
    res.status(401).json({ error: 'Unauthorized: invalid or missing x-api-key' });
    return;
  }
  next();
}
