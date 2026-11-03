// Local test-only wire endpoint. Never use this as the production database.
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const { PGlite } = await import(pathToFileURL(process.env.LEAFREEF_PGLITE_MODULE).href);
const { PGLiteSocketServer } = await import(pathToFileURL(process.env.LEAFREEF_PGLITE_SOCKET_MODULE).href);
const db = await PGlite.create();
await db.exec(readFileSync(process.argv[2],'utf8'));
// A just-closed TCP connection may still be detaching when the next request
// connects. The default single slot rejects that legitimate sequential reuse.
// Allow cleanup overlap; this does not make PGlite a concurrent PG server.
const server = new PGLiteSocketServer({db,port:Number(process.argv[3]),host:'127.0.0.1',maxConnections:8,inspect:false});
await server.start();
writeFileSync(process.argv[4],'ready',{mode:0o600});
process.on('SIGTERM',async()=>{
  await server.stop();
  await db.close();
  process.exit(0);
});
