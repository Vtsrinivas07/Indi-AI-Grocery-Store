import { Pool, PoolClient, QueryResult, QueryResultRow } from 'pg';

export interface DbQueryClient {
  query<T extends QueryResultRow = QueryResultRow>(
    text: string,
    params?: unknown[],
  ): Promise<QueryResult<T>>;
}

export interface DbPoolLike extends DbQueryClient {
  connect(): Promise<PoolClient>;
  end(): Promise<void>;
}

function buildConnectionString(): string {
  if (process.env.DATABASE_URL) {
    return process.env.DATABASE_URL;
  }
  const host = process.env.POSTGRES_HOST || 'localhost';
  const port = process.env.POSTGRES_PORT || '5432';
  const db = process.env.POSTGRES_DB || 'indi_kirana';
  const user = process.env.DB_APP_USER || process.env.POSTGRES_USER || 'kirana_app';
  const password = process.env.DB_APP_PASSWORD || process.env.DB_OWNER_PASSWORD || '';
  return `postgresql://${encodeURIComponent(user)}:${encodeURIComponent(password)}@${host}:${port}/${db}`;
}

let _pool: Pool | null = null;

export function getPool(): Pool {
  if (!_pool) {
    _pool = new Pool({
      connectionString: buildConnectionString(),
      max: Number(process.env.DB_POOL_MAX || 10),
      idleTimeoutMillis: 30_000,
      connectionTimeoutMillis: 5_000,
    });
  }
  return _pool;
}

export async function closePool(): Promise<void> {
  if (_pool) {
    await _pool.end();
    _pool = null;
  }
}
