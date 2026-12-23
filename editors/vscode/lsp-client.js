'use strict';

const { spawn } = require('child_process');

/**
 * Minimal, zero-dependency LSP JSON-RPC 2.0 stdio client.
 * Handles split/coalesced chunks and multi-byte UTF-8 Content-Length framing accurately.
 */
class StrataLspClient {
    constructor({ command, args = [], rootUri = null, outputChannel, trace = 'off', onNotification, onStateChange }) {
        this.command = command;
        this.args = args;
        this.rootUri = rootUri;
        this.out = outputChannel;
        this.trace = trace;
        this.onNotification = onNotification || (() => {});
        this.onStateChange = onStateChange || (() => {});
        this.proc = null;
        this.buf = Buffer.alloc(0);
        this.pending = new Map();
        this.nextId = 1;
        this.ready = false;
        this.stopping = false;
        this.capabilities = {};
        this.serverInfo = null;
        this.restarts = 0;
    }

    async start() {
        if (this.proc) return;
        this.stopping = false;
        this.buf = Buffer.alloc(0);
        this.onStateChange('starting');
        this.out.appendLine(`[strata-lsp] spawning: ${this.command} ${this.args.join(' ')}`);

        const proc = spawn(this.command, this.args, { stdio: ['pipe', 'pipe', 'pipe'] });
        this.proc = proc;

        proc.stdout.on('data', chunk => this._onData(chunk));
        proc.stderr.on('data', chunk => this.out.appendLine(`[strata-lsp stderr] ${chunk.toString('utf8').trimEnd()}`));
        proc.on('error', err => {
            this.out.appendLine(`[strata-lsp] spawn error: ${err.message}`);
            this.ready = false;
            this.onStateChange('error', err.message);
            this._rejectAll(err);
        });
        proc.on('exit', (code, signal) => {
            this.out.appendLine(`[strata-lsp] exited (code=${code}, signal=${signal})`);
            this.proc = null;
            this.ready = false;
            this._rejectAll(new Error(`strata-lsp exited (${code})`));
            if (!this.stopping) {
                this.onStateChange('stopped');
                if (this.restarts < 3) {
                    this.restarts += 1;
                    const delay = 500 * this.restarts;
                    this.out.appendLine(`[strata-lsp] auto-restart #${this.restarts} in ${delay}ms`);
                    setTimeout(() => { if (!this.stopping) this.start().catch(() => {}); }, delay);
                }
            }
        });

        const initRes = await this.request('initialize', {
            processId: process.pid,
            rootUri: this.rootUri,
            capabilities: {
                textDocument: {
                    hover: { contentFormat: ['markdown', 'plaintext'] },
                    completion: { completionItem: { snippetSupport: false, documentationFormat: ['markdown', 'plaintext'] } },
                    signatureHelp: { signatureInformation: { documentationFormat: ['markdown', 'plaintext'] } },
                    publishDiagnostics: { codeDescriptionSupport: true, dataSupport: true },
                    codeAction: { codeActionLiteralSupport: { codeActionKind: { valueSet: ['quickfix', 'source'] } } },
                    rename: { prepareSupport: true },
                    semanticTokens: { requests: { full: true } }
                },
                workspace: { symbol: { dynamicRegistration: false } }
            },
            clientInfo: { name: 'vscode-strata', version: '0.9.0' }
        }, 10000);

        this.capabilities = (initRes && initRes.capabilities) || {};
        this.serverInfo = (initRes && initRes.serverInfo) || { name: 'strata-lsp', version: '?' };
        this.notify('initialized', {});
        this.ready = true;
        this.restarts = 0;
        this.onStateChange('ready', this.serverInfo.version);
        this.out.appendLine(`[strata-lsp] ready: ${this.serverInfo.name} ${this.serverInfo.version}`);
        return initRes;
    }

    async stop() {
        this.stopping = true;
        if (!this.proc) return;
        try {
            if (this.ready) await this.request('shutdown', null, 2000).catch(() => {});
            this.notify('exit', null);
        } catch (_) {}
        const p = this.proc;
        setTimeout(() => { if (p && !p.killed) { try { p.kill(); } catch (_) {} } }, 300);
        this.proc = null;
        this.ready = false;
        this.onStateChange('stopped');
    }

    _sendRaw(obj) {
        if (!this.proc || !this.proc.stdin.writable) return false;
        const body = Buffer.from(JSON.stringify(obj), 'utf8');
        const hdr = Buffer.from(`Content-Length: ${body.length}\r\n\r\n`, 'ascii');
        if (this.trace === 'messages') {
            this.out.appendLine(`[-> lsp] ${body.toString('utf8').slice(0, 400)}`);
        }
        this.proc.stdin.write(hdr);
        this.proc.stdin.write(body);
        return true;
    }

    notify(method, params) {
        this._sendRaw({ jsonrpc: '2.0', method, params });
    }

    request(method, params, timeoutMs = 8000) {
        if (!this.proc) return Promise.reject(new Error('strata-lsp is not running'));
        const id = this.nextId++;
        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => {
                if (this.pending.has(id)) {
                    this.pending.delete(id);
                    reject(new Error(`LSP timeout: ${method}`));
                }
            }, timeoutMs);
            this.pending.set(id, {
                resolve: val => { clearTimeout(timer); resolve(val); },
                reject: err => { clearTimeout(timer); reject(err); }
            });
            if (!this._sendRaw({ jsonrpc: '2.0', id, method, params })) {
                clearTimeout(timer);
                this.pending.delete(id);
                reject(new Error('strata-lsp stdin closed'));
            }
        });
    }

    _onData(chunk) {
        this.buf = Buffer.concat([this.buf, chunk]);
        while (true) {
            const hdrEnd = this.buf.indexOf('\r\n\r\n');
            if (hdrEnd < 0) break;
            const hdr = this.buf.slice(0, hdrEnd).toString('ascii');
            const m = /Content-Length:\s*(\d+)/i.exec(hdr);
            if (!m) {
                this.out.appendLine(`[strata-lsp] malformed header: ${hdr}`);
                this.buf = this.buf.slice(hdrEnd + 4);
                continue;
            }
            const len = parseInt(m[1], 10);
            if (this.buf.length < hdrEnd + 4 + len) break;
            const body = this.buf.slice(hdrEnd + 4, hdrEnd + 4 + len).toString('utf8');
            this.buf = this.buf.slice(hdrEnd + 4 + len);
            if (this.trace === 'messages') {
                this.out.appendLine(`[<- lsp] ${body.slice(0, 400)}`);
            }
            let msg;
            try { msg = JSON.parse(body); }
            catch (err) {
                this.out.appendLine(`[strata-lsp] JSON parse error: ${err.message}`);
                continue;
            }
            if (msg.id !== undefined && this.pending.has(msg.id)) {
                const entry = this.pending.get(msg.id);
                this.pending.delete(msg.id);
                if (msg.error) entry.reject(new Error(msg.error.message || 'LSP error'));
                else entry.resolve(msg.result);
            } else if (msg.method) {
                this.onNotification(msg.method, msg.params);
            }
        }
    }

    _rejectAll(err) {
        for (const [, entry] of this.pending) entry.reject(err);
        this.pending.clear();
    }
}

module.exports = { StrataLspClient };
