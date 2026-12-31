import { Router } from 'express';
import path from 'node:path';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { getSetting, setSetting } from '../db.js';
import { requireAdmin } from '../middleware/requireAdmin.js';
import { backupStatus } from '../services/backupStatus.js';
import { config } from '../config.js';
import { createAppBackup } from '../services/nightlyAppBackup.js';
export const settingsRouter = Router();
// contacts_distance_lookup: '1' = look up contacts' distance from home, which sends their street
// address to OpenStreetMap (services/geocodeAddress.ts) — off unless a parent turns it on.
// weather_off: '1' = no weather at all — nothing is asked of Open-Meteo (routes/weather.ts).
// weekly_report_off: '1' = no 📬 weekly report emails (services/weeklyReport.ts).
const KEYS = ['idle_timeout_seconds', 'slideshow_interval_seconds', 'contacts_distance_lookup', 'weather_off', 'weekly_report_off',
    // ☀️ Morning briefing on the wall screen: '1' = on, and the hours it shows between (start, end).
    'morning_briefing', 'morning_briefing_start', 'morning_briefing_end',
    // 🎞️ Weekly recap on the weekend screensaver: '1' = off.
    'recap_off',
    // ✅ Email parents when something's waiting for their OK: '1' = off.
    'approval_email_off',
    // 🏠 Who's home on Home, the Family Board and the screensaver: '1' = hidden.
    'whos_home_off'];
// GET stays open: every kiosk/phone reads this on load to drive its own idle-screensaver timer,
// regardless of whether anyone's logged in to Settings.
settingsRouter.get('/', (_req, res) => {
    const result = {};
    for (const key of KEYS)
        result[key] = getSetting(key);
    res.json(result);
});
/** GET /backup-status — 💾 the Settings card: the Pi's nightly backup and weekly check (docs/STORAGE_DRIVES.md),
 *  the app's newest own backup, and the share drive's free space. Read-only. */
settingsRouter.get('/backup-status', requireAdmin, (_req, res, next) => {
    backupStatus().then((s) => res.json(s), next);
});
settingsRouter.patch('/', requireAdmin, (req, res) => {
    for (const key of KEYS) {
        if (req.body[key] !== undefined)
            setSetting(key, String(req.body[key]));
    }
    const result = {};
    for (const key of KEYS)
        result[key] = getSetting(key);
    res.json(result);
});
/** POST /backup-create — create a fresh app backup (database + uploads) right now */
settingsRouter.post('/backup-create', requireAdmin, async (_req, res, next) => {
    try {
        const stamp = await createAppBackup();
        res.json({ ok: true, name: stamp, message: `Backup created: ${stamp}` });
    }
    catch (e) {
        next(e);
    }
});
/** GET /backup-download — stream the latest app backup as a .tar.gz */
settingsRouter.get('/backup-download', requireAdmin, async (_req, res, next) => {
    try {
        const root = path.join(config.dataDir, 'backups');
        const names = (await fsp.readdir(root, { withFileTypes: true }))
            .filter((d) => d.isDirectory())
            .map((d) => d.name)
            .sort();
        const name = names[names.length - 1];
        if (!name)
            return res.status(404).json({ error: 'No backup found' });
        const backupPath = path.join(root, name);
        res.setHeader('Content-Type', 'application/gzip');
        res.setHeader('Content-Disposition', `attachment; filename="fhc-backup-${name}.tar.gz"`);
        const tar = spawn('tar', ['czf', '-', '-C', root, name]);
        tar.stdout.pipe(res);
        tar.stderr.on('data', (d) => console.error('tar stderr:', d.toString()));
        tar.on('error', (e) => { if (!res.headersSent)
            next(e); });
        tar.on('close', (code) => { if (code && !res.headersSent)
            next(new Error(`tar exited ${code}`)); });
    }
    catch (e) {
        next(e);
    }
});
/** POST /backup-restore — upload a .tar.gz backup and extract it into data/backups/ as a new folder */
settingsRouter.post('/backup-restore', requireAdmin, (req, res, next) => {
    const root = path.join(config.dataDir, 'backups');
    const tmpFile = path.join(root, `_upload-${Date.now()}.tar.gz`);
    const ws = fs.createWriteStream(tmpFile);
    req.pipe(ws);
    ws.on('error', (e) => { fs.unlink(tmpFile, () => { }); next(e); });
    ws.on('finish', () => {
        const tar = spawn('tar', ['xzf', tmpFile, '-C', root]);
        tar.on('error', (e) => { fs.unlink(tmpFile, () => { }); next(e); });
        tar.on('close', (code) => {
            fs.unlink(tmpFile, () => { });
            if (code)
                return res.status(500).json({ error: `tar exited with code ${code}` });
            res.json({ ok: true, message: 'Backup restored. Restart the server to load it.' });
        });
    });
});
