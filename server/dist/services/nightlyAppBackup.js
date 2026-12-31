import { spawn } from 'node:child_process';
import fsp from 'node:fs/promises';
import path from 'node:path';
import cron from 'node-cron';
import { config } from '../config.js';
/**
 * 💾 Nightly app backup: every night at 3:00 AM, creates a snapshot of the database,
 * avatars, sounds and uploads into server/data/backups/<timestamp>/. This runs inside
 * the app itself — no Pi backup service or external setup needed. Keeps the last 14
 * backups and removes older ones.
 */
const MAX_BACKUPS = 14;
export async function createAppBackup() {
    const root = path.join(config.dataDir, 'backups');
    await fsp.mkdir(root, { recursive: true });
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    const dest = path.join(root, stamp);
    await fsp.mkdir(dest);
    const dbPath = path.join(config.dataDir, 'familyhomecenter.db');
    const dbDest = path.join(dest, 'familyhomecenter.db');
    const usedSqlite = await new Promise((resolve) => {
        const proc = spawn('sqlite3', [dbPath, `.backup '${dbDest}'`]);
        proc.on('error', () => resolve(false));
        proc.on('close', (code) => resolve(code === 0));
    });
    if (!usedSqlite) {
        await fsp.copyFile(dbPath, dbDest);
        for (const ext of ['-wal', '-shm']) {
            try {
                await fsp.copyFile(dbPath + ext, dbDest + ext);
            }
            catch { }
        }
    }
    for (const folder of ['avatars', 'sounds', 'uploads']) {
        const src = path.join(config.dataDir, folder);
        try {
            const stat = await fsp.stat(src);
            if (stat.isDirectory()) {
                const cp = spawn('cp', ['-a', src, path.join(dest, folder)]);
                await new Promise((resolve, reject) => {
                    cp.on('error', reject);
                    cp.on('close', (code) => code ? reject(new Error(`cp ${folder} exited ${code}`)) : resolve());
                });
            }
        }
        catch { }
    }
    // prune old backups beyond MAX_BACKUPS
    try {
        const names = (await fsp.readdir(root, { withFileTypes: true }))
            .filter((d) => d.isDirectory() && !d.name.startsWith('_'))
            .map((d) => d.name)
            .sort();
        if (names.length > MAX_BACKUPS) {
            for (const old of names.slice(0, names.length - MAX_BACKUPS)) {
                await fsp.rm(path.join(root, old), { recursive: true, force: true });
            }
        }
    }
    catch { }
    return stamp;
}
let scheduled = false;
export function startNightlyAppBackup() {
    if (scheduled)
        return;
    scheduled = true;
    // every night at 3:00 AM
    cron.schedule('0 3 * * *', async () => {
        try {
            const name = await createAppBackup();
            console.log(`[nightly-backup] App backup created: ${name}`);
        }
        catch (e) {
            console.error('[nightly-backup] Failed:', e);
        }
    });
    console.log('[nightly-backup] Scheduled nightly app backup at 3:00 AM');
}
