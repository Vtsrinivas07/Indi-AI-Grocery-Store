import { closePool, getPool } from './db';
import { createApp } from './app';

const PORT = Number(process.env.PORT || 3000);
const HOST = process.env.HOST || '0.0.0.0';

const pool = getPool();
const app = createApp(pool);

const server = app.listen(PORT, HOST, () => {
  console.log(`Indi AI Kirana MCP + API server listening on http://${HOST}:${PORT}`);
});

async function shutdown(signal: string): Promise<void> {
  console.log(`Received ${signal}, shutting down...`);
  server.close(async () => {
    await closePool();
    process.exit(0);
  });
}

process.on('SIGINT', () => void shutdown('SIGINT'));
process.on('SIGTERM', () => void shutdown('SIGTERM'));
