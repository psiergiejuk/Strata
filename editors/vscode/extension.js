'use strict';

const fs = require('fs');
const path = require('path');
const { execFile } = require('child_process');
const vscode = require('vscode');
const { StrataLspClient } = require('./lsp-client');

const SEMANTIC_TYPES = [
    'namespace', 'type', 'struct', 'enum', 'function', 'method',
    'variable', 'parameter', 'keyword', 'comment', 'string', 'number',
    'macro', 'operator'
];
const SEMANTIC_LEGEND = new vscode.SemanticTokensLegend(SEMANTIC_TYPES, []);
const STRATA_SEL = [{ scheme: 'file', language: 'strata' }];

let client = null;
let diagCollection = null;
let outChannel = null;
let cliOut = null;
let statusBar = null;
let testCtrl = null;
let activeTerminal = null;

function cfg() { return vscode.workspace.getConfiguration('strata'); }

function isExecutable(p) {
    try { fs.accessSync(p, fs.constants.X_OK); return true; } catch (_) { return false; }
}

function findTool(settingKey, candidates) {
    const custom = cfg().get(settingKey, '').trim();
    if (custom) return custom;
    const folders = vscode.workspace.workspaceFolders || [];
    for (const f of folders) {
        for (const rel of candidates) {
            const full = path.join(f.uri.fsPath, rel);
            if (isExecutable(full)) return full;
        }
    }
    const base = path.basename(candidates[0]);
    const dirs = (process.env.PATH || '').split(path.delimiter);
    for (const d of dirs) {
        if (!d) continue;
        const full = path.join(d, base);
        if (isExecutable(full)) return full;
    }
    return base;
}

function getCli() { return findTool('cli.path', ['build/strata', 'bin/strata', 'strata']); }
function getLsp() { return findTool('lsp.path', ['build/strata-lsp', 'bin/strata-lsp', 'strata-lsp']); }

function toRange(r) {
    if (!r || !r.start || !r.end) return new vscode.Range(0, 0, 0, 1);
    return new vscode.Range(
        Math.max(0, r.start.line), Math.max(0, r.start.character),
        Math.max(0, r.end.line), Math.max(0, r.end.character)
    );
}
function posArg(pos) { return { line: pos.line, character: pos.character }; }

function mapSymKind(k) {
    const m = {
        2: vscode.SymbolKind.Module, 6: vscode.SymbolKind.Method, 10: vscode.SymbolKind.Enum,
        12: vscode.SymbolKind.Function, 13: vscode.SymbolKind.Variable, 14: vscode.SymbolKind.Constant,
        23: vscode.SymbolKind.Struct, 26: vscode.SymbolKind.TypeParameter
    };
    return m[k] || vscode.SymbolKind.Function;
}

function mapCompKind(k) {
    const m = {
        2: vscode.CompletionItemKind.Method, 3: vscode.CompletionItemKind.Function,
        6: vscode.CompletionItemKind.Variable, 7: vscode.CompletionItemKind.Class,
        9: vscode.CompletionItemKind.Module, 13: vscode.CompletionItemKind.Enum,
        14: vscode.CompletionItemKind.Keyword, 21: vscode.CompletionItemKind.Constant,
        22: vscode.CompletionItemKind.Struct
    };
    return m[k] || vscode.CompletionItemKind.Text;
}

function mapFoldKind(k) {
    if (k === 'comment') return vscode.FoldingRangeKind.Comment;
    if (k === 'imports') return vscode.FoldingRangeKind.Imports;
    return vscode.FoldingRangeKind.Region;
}

function handleNotification(method, params) {
    if (method === 'textDocument/publishDiagnostics' && params && params.uri) {
        const uri = vscode.Uri.parse(params.uri);
        const list = (params.diagnostics || []).map(d => {
            const sev = d.severity === 2 ? vscode.DiagnosticSeverity.Warning
                : d.severity === 3 ? vscode.DiagnosticSeverity.Information
                : vscode.DiagnosticSeverity.Error;
            const diag = new vscode.Diagnostic(toRange(d.range), d.message || 'error', sev);
            diag.source = d.source || 'strata';
            if (d.code !== undefined) diag.code = String(d.code);
            return diag;
        });
        diagCollection.set(uri, list);
    }
}

function updateStatus(state, info) {
    if (!statusBar) return;
    if (state === 'ready') {
        statusBar.text = `$(zap) STRATA ${info || '0.9.0'}`;
        statusBar.tooltip = 'STRATA LSP ready — click for actions';
        statusBar.backgroundColor = undefined;
    } else if (state === 'starting') {
        statusBar.text = '$(sync~spin) STRATA';
        statusBar.tooltip = 'Starting strata-lsp...';
    } else if (state === 'error') {
        statusBar.text = '$(warning) STRATA LSP';
        statusBar.tooltip = `STRATA LSP error: ${info || 'unknown'} — click to retry`;
        statusBar.backgroundColor = new vscode.ThemeColor('statusBarItem.warningBackground');
    } else {
        statusBar.text = '$(circle-slash) STRATA';
        statusBar.tooltip = 'STRATA LSP stopped';
    }
    statusBar.show();
}

async function startLsp() {
    if (!cfg().get('lsp.enabled', true)) {
        updateStatus('stopped');
        return;
    }
    if (client) await client.stop();
    const lspBin = getLsp();
    const cliBin = getCli();
    const rootUri = (vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders[0])
        ? vscode.workspace.workspaceFolders[0].uri.toString() : null;

    client = new StrataLspClient({
        command: lspBin,
        args: isExecutable(cliBin) ? ['--stdio', cliBin] : ['--stdio'],
        rootUri,
        outputChannel: outChannel,
        trace: cfg().get('trace.server', 'off'),
        onNotification: handleNotification,
        onStateChange: updateStatus
    });
    try {
        await client.start();
        for (const doc of vscode.workspace.textDocuments) {
            if (doc.languageId === 'strata' && doc.uri.scheme === 'file') {
                client.notify('textDocument/didOpen', {
                    textDocument: { uri: doc.uri.toString(), languageId: 'strata', version: doc.version, text: doc.getText() }
                });
            }
        }
    } catch (err) {
        updateStatus('error', err.message);
        vscode.window.showWarningMessage(`Could not start strata-lsp (${lspBin}): ${err.message}`);
    }
}

async function lspReq(method, params, fallback) {
    if (!client || !client.ready) return fallback;
    try {
        const res = await client.request(method, params);
        return res === undefined || res === null ? fallback : res;
    } catch (err) {
        outChannel.appendLine(`[strata-lsp] ${method} failed: ${err.message}`);
        return fallback;
    }
}

function getTerminal() {
    if (activeTerminal && !activeTerminal.exitStatus) return activeTerminal;
    activeTerminal = vscode.window.createTerminal('STRATA');
    return activeTerminal;
}

function activeCoreFile() {
    const ed = vscode.window.activeTextEditor;
    if (!ed || ed.document.languageId !== 'strata') {
        vscode.window.showInformationMessage('Open a STRATA (.core) file first.');
        return null;
    }
    return ed.document;
}

function runCliInTerminal(args, docToSave) {
    const go = () => {
        const term = getTerminal();
        term.show(true);
        const cmd = [getCli(), ...args].map(a => /[\s"'\\]/.test(a) ? JSON.stringify(a) : a).join(' ');
        term.sendText(cmd);
    };
    if (docToSave && docToSave.isDirty) docToSave.save().then(go);
    else go();
}

function runCliCapture(args, cwd) {
    return new Promise((resolve) => {
        execFile(getCli(), args, { cwd, maxBuffer: 4 * 1024 * 1024 }, (err, stdout, stderr) => {
            resolve({ code: err ? (err.code || 1) : 0, stdout: stdout || '', stderr: stderr || '' });
        });
    });
}

function discoverTestsInDoc(doc, parent) {
    const items = [];
    const lines = doc.getText().split(/\r?\n/);
    const re = /^\s*(gui_)?test\s+"([^"]+)"/;
    for (let i = 0; i < lines.length; i++) {
        const m = re.exec(lines[i]);
        if (!m) continue;
        const label = m[2];
        const id = `${doc.uri.fsPath}::${label}`;
        const item = testCtrl.createTestItem(id, (m[1] ? '[gui] ' : '') + label, doc.uri);
        item.range = new vscode.Range(i, 0, i, lines[i].length);
        parent.children.add(item);
        items.push(item);
    }
    return items;
}

function refreshTestFile(doc) {
    if (!testCtrl || !doc || doc.languageId !== 'strata' || doc.uri.scheme !== 'file') return;
    const fid = doc.uri.fsPath;
    let fileItem = testCtrl.items.get(fid);
    if (!fileItem) {
        fileItem = testCtrl.createTestItem(fid, path.basename(fid), doc.uri);
        testCtrl.items.add(fileItem);
    }
    fileItem.children.replace([]);
    discoverTestsInDoc(doc, fileItem);
    if (fileItem.children.size === 0) testCtrl.items.delete(fid);
}

function registerLspProviders(ctx) {
    ctx.subscriptions.push(
        vscode.languages.registerHoverProvider(STRATA_SEL, {
            async provideHover(doc, pos) {
                const res = await lspReq('textDocument/hover', {
                    textDocument: { uri: doc.uri.toString() }, position: posArg(pos)
                }, null);
                if (!res || !res.contents) return null;
                const val = typeof res.contents === 'string' ? res.contents : res.contents.value;
                const md = new vscode.MarkdownString(val || '');
                md.isTrusted = false;
                return new vscode.Hover(md);
            }
        }),
        vscode.languages.registerCompletionItemProvider(STRATA_SEL, {
            async provideCompletionItems(doc, pos) {
                const res = await lspReq('textDocument/completion', {
                    textDocument: { uri: doc.uri.toString() }, position: posArg(pos)
                }, null);
                const items = Array.isArray(res) ? res : (res && res.items) || [];
                return items.map(it => {
                    const ci = new vscode.CompletionItem(it.label, mapCompKind(it.kind));
                    if (it.detail) ci.detail = it.detail;
                    if (it.documentation) {
                        const txt = typeof it.documentation === 'string' ? it.documentation : it.documentation.value;
                        ci.documentation = new vscode.MarkdownString(txt);
                    }
                    return ci;
                });
            }
        }, '.', '@'),
        vscode.languages.registerSignatureHelpProvider(STRATA_SEL, {
            async provideSignatureHelp(doc, pos) {
                const res = await lspReq('textDocument/signatureHelp', {
                    textDocument: { uri: doc.uri.toString() }, position: posArg(pos)
                }, null);
                if (!res || !res.signatures || !res.signatures.length) return null;
                const sh = new vscode.SignatureHelp();
                sh.activeSignature = res.activeSignature || 0;
                sh.activeParameter = res.activeParameter || 0;
                sh.signatures = res.signatures.map(s => {
                    const si = new vscode.SignatureInformation(s.label, s.documentation ? new vscode.MarkdownString(s.documentation) : undefined);
                    return si;
                });
                return sh;
            }
        }, '(', ','),
        vscode.languages.registerDefinitionProvider(STRATA_SEL, {
            async provideDefinition(doc, pos) {
                const res = await lspReq('textDocument/definition', {
                    textDocument: { uri: doc.uri.toString() }, position: posArg(pos)
                }, null);
                if (!res || !res.uri) return null;
                return new vscode.Location(vscode.Uri.parse(res.uri), toRange(res.range));
            }
        }),
        vscode.languages.registerReferenceProvider(STRATA_SEL, {
            async provideReferences(doc, pos, context) {
                const res = await lspReq('textDocument/references', {
                    textDocument: { uri: doc.uri.toString() }, position: posArg(pos),
                    context: { includeDeclaration: context.includeDeclaration }
                }, []);
                return (res || []).map(l => new vscode.Location(vscode.Uri.parse(l.uri), toRange(l.range)));
            }
        }),
        vscode.languages.registerDocumentHighlightProvider(STRATA_SEL, {
            async provideDocumentHighlights(doc, pos) {
                const res = await lspReq('textDocument/documentHighlight', {
                    textDocument: { uri: doc.uri.toString() }, position: posArg(pos)
                }, []);
                return (res || []).map(h => new vscode.DocumentHighlight(toRange(h.range), vscode.DocumentHighlightKind.Read));
            }
        }),
        vscode.languages.registerRenameProvider(STRATA_SEL, {
            async prepareRename(doc, pos) {
                const res = await lspReq('textDocument/prepareRename', {
                    textDocument: { uri: doc.uri.toString() }, position: posArg(pos)
                }, null);
                if (!res || !res.range) throw new Error('Cannot rename this token');
                return { range: toRange(res.range), placeholder: res.placeholder };
            },
            async provideRenameEdits(doc, pos, newName) {
                const res = await lspReq('textDocument/rename', {
                    textDocument: { uri: doc.uri.toString() }, position: posArg(pos), newName
                }, null);
                if (!res || !res.changes) return null;
                const we = new vscode.WorkspaceEdit();
                for (const [uriStr, edits] of Object.entries(res.changes)) {
                    const u = vscode.Uri.parse(uriStr);
                    for (const e of edits) we.replace(u, toRange(e.range), e.newText);
                }
                return we;
            }
        }),
        vscode.languages.registerCodeActionsProvider(STRATA_SEL, {
            async provideCodeActions(doc, range, context) {
                if (!context.diagnostics.length) return [];
                const diags = context.diagnostics.map(d => ({
                    range: { start: posArg(d.range.start), end: posArg(d.range.end) },
                    message: d.message,
                    code: d.code,
                    severity: 1
                }));
                const res = await lspReq('textDocument/codeAction', {
                    textDocument: { uri: doc.uri.toString() },
                    range: { start: posArg(range.start), end: posArg(range.end) },
                    context: { diagnostics: diags }
                }, []);
                return (res || []).map(a => {
                    const ca = new vscode.CodeAction(a.title, vscode.CodeActionKind.QuickFix);
                    ca.isPreferred = Boolean(a.isPreferred);
                    if (a.edit && a.edit.changes) {
                        const we = new vscode.WorkspaceEdit();
                        for (const [uriStr, edits] of Object.entries(a.edit.changes)) {
                            const u = vscode.Uri.parse(uriStr);
                            for (const e of edits) we.replace(u, toRange(e.range), e.newText);
                        }
                        ca.edit = we;
                    }
                    return ca;
                });
            }
        }, { providedCodeActionKinds: [vscode.CodeActionKind.QuickFix] }),
        vscode.languages.registerDocumentSymbolProvider(STRATA_SEL, {
            async provideDocumentSymbols(doc) {
                const res = await lspReq('textDocument/documentSymbol', {
                    textDocument: { uri: doc.uri.toString() }
                }, []);
                return (res || []).map(s => new vscode.DocumentSymbol(
                    s.name, '', mapSymKind(s.kind), toRange(s.range), toRange(s.selectionRange || s.range)
                ));
            }
        }),
        vscode.languages.registerWorkspaceSymbolProvider({
            async provideWorkspaceSymbols(query) {
                const res = await lspReq('workspace/symbol', { query }, []);
                return (res || []).map(s => new vscode.SymbolInformation(
                    s.name, mapSymKind(s.kind), '',
                    new vscode.Location(vscode.Uri.parse(s.location.uri), toRange(s.location.range))
                ));
            }
        }),
        vscode.languages.registerDocumentFormattingEditProvider(STRATA_SEL, {
            async provideDocumentFormattingEdits(doc, options) {
                const res = await lspReq('textDocument/formatting', {
                    textDocument: { uri: doc.uri.toString() },
                    options: { tabSize: options.tabSize, insertSpaces: options.insertSpaces }
                }, []);
                return (res || []).map(e => vscode.TextEdit.replace(toRange(e.range), e.newText));
            }
        }),
        vscode.languages.registerFoldingRangeProvider(STRATA_SEL, {
            async provideFoldingRanges(doc) {
                const res = await lspReq('textDocument/foldingRange', {
                    textDocument: { uri: doc.uri.toString() }
                }, []);
                return (res || []).map(f => new vscode.FoldingRange(f.startLine, f.endLine, mapFoldKind(f.kind)));
            }
        }),
        vscode.languages.registerDocumentSemanticTokensProvider(STRATA_SEL, {
            async provideDocumentSemanticTokens(doc) {
                const res = await lspReq('textDocument/semanticTokens/full', {
                    textDocument: { uri: doc.uri.toString() }
                }, null);
                if (!res || !Array.isArray(res.data)) return null;
                return new vscode.SemanticTokens(new Uint32Array(res.data));
            }
        }, SEMANTIC_LEGEND),
        vscode.languages.registerCodeLensProvider(STRATA_SEL, {
            provideCodeLenses(doc) {
                if (!cfg().get('codeLens.enabled', true)) return [];
                const lenses = [];
                const lines = doc.getText().split(/\r?\n/);
                for (let i = 0; i < lines.length; i++) {
                    const m = /^\s*(gui_)?test\s+"([^"]+)"/.exec(lines[i]);
                    if (m) {
                        const r = new vscode.Range(i, 0, i, 0);
                        lenses.push(new vscode.CodeLens(r, {
                            title: m[1] ? '🧪 Run GUI Test' : '🧪 Run Test',
                            command: 'strata.testSingle',
                            arguments: [doc.uri.fsPath, m[2], Boolean(m[1])]
                        }));
                    }
                }
                if (lines.length > 0 && !/\/std\/[^/]+\.core$/.test(doc.uri.fsPath)) {
                    const r = new vscode.Range(0, 0, 0, 0);
                    lenses.push(new vscode.CodeLens(r, { title: '▶ Run', command: 'strata.runFile' }));
                    lenses.push(new vscode.CodeLens(r, { title: '📊 Xray', command: 'strata.xrayFile' }));
                    lenses.push(new vscode.CodeLens(r, { title: '🛡 Verify', command: 'strata.verifyFile' }));
                }
                return lenses;
            }
        })
    );
}

function registerTasksAndTests(ctx) {
    ctx.subscriptions.push(vscode.tasks.registerTaskProvider('strata', {
        provideTasks() {
            const folders = vscode.workspace.workspaceFolders;
            if (!folders || !folders.length) return [];
            const cli = getCli();
            const defs = [
                ['test --all', ['test', '--all']],
                ['build', ['build', '${file}']],
                ['test', ['test', '${file}']],
                ['check', ['check', '${file}']],
                ['verify', ['verify', '${file}']],
                ['bench', ['bench', '${file}']]
            ];
            return defs.map(([name, args]) => {
                const t = new vscode.Task({ type: 'strata', command: name }, vscode.TaskScope.Workspace, `STRATA: ${name}`, 'strata', new vscode.ProcessExecution(cli, args), '$strata');
                if (name === 'build') t.group = vscode.TaskGroup.Build;
                if (name === 'test --all') t.group = vscode.TaskGroup.Test;
                return t;
            });
        },
        resolveTask() { return undefined; }
    }));

    testCtrl = vscode.tests.createTestController('strataTests', 'STRATA Tests');
    ctx.subscriptions.push(testCtrl);
    testCtrl.createRunProfile('Run STRATA Tests', vscode.TestRunProfileKind.Run, async (request, token) => {
        const run = testCtrl.createTestRun(request);
        const queue = [];
        if (request.include) {
            for (const item of request.include) {
                if (item.children.size > 0) item.children.forEach(c => queue.push(c));
                else queue.push(item);
            }
        } else {
            testCtrl.items.forEach(f => f.children.forEach(c => queue.push(c)));
        }
        const cwd = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || process.cwd();
        for (const item of queue) {
            if (token.isCancellationRequested) break;
            run.started(item);
            const [filePath, testName] = item.id.split('::');
            const isGui = item.label.startsWith('[gui] ');
            const args = ['test', filePath, '--filter', testName, '--json'];
            if (isGui) args.push('--tag', 'gui');
            const t0 = Date.now();
            const res = await runCliCapture(args, cwd);
            const dt = Date.now() - t0;
            if (res.code === 0) run.passed(item, dt);
            else run.failed(item, new vscode.TestMessage((res.stdout + '\n' + res.stderr).trim()), dt);
        }
        run.end();
    }, true);
}

function registerCommands(ctx) {
    const reg = (id, fn) => ctx.subscriptions.push(vscode.commands.registerCommand(id, fn));
    reg('strata.runFile', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['run', d.uri.fsPath], d); });
    reg('strata.buildFile', () => {
        const d = activeCoreFile();
        if (!d) return;
        const t = cfg().get('defaultTarget', 'linux-x86_64');
        const args = ['build', d.uri.fsPath];
        if (t && t !== 'linux-x86_64') args.push('--target', t);
        runCliInTerminal(args, d);
    });
    reg('strata.buildUniversal', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['build', '--target', 'universal-x86_64', d.uri.fsPath, '-o', d.uri.fsPath.replace(/\.core$/, '_uni.exe')], d); });
    reg('strata.buildWindows', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['build', '--target', 'windows-x86_64', d.uri.fsPath, '-o', d.uri.fsPath.replace(/\.core$/, '.exe')], d); });
    reg('strata.buildAndroid', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['build', '--target', 'android-arm64', d.uri.fsPath], d); });
    reg('strata.buildEsp32', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['build', '--target', 'esp32-c3', d.uri.fsPath], d); });
    reg('strata.testFile', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['test', d.uri.fsPath], d); });
    reg('strata.testAll', () => runCliInTerminal(['test', '--all']));
    reg('strata.testSingle', (fp, name, isGui) => {
        const args = ['test', fp, '--filter', name];
        if (isGui) args.push('--tag', 'gui');
        runCliInTerminal(args);
    });
    reg('strata.benchFile', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['bench', d.uri.fsPath], d); });
    reg('strata.xrayFile', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['xray', d.uri.fsPath], d); });
    reg('strata.verifyFile', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['verify', d.uri.fsPath], d); });
    reg('strata.docFile', () => { const d = activeCoreFile(); if (d) runCliInTerminal(['doc', d.uri.fsPath], d); });
    reg('strata.repl', () => runCliInTerminal(['repl']));
    reg('strata.syncPackages', () => runCliInTerminal(['sync']));
    reg('strata.newProject', async () => {
        const name = await vscode.window.showInputBox({ prompt: 'New STRATA project directory name' });
        if (name) runCliInTerminal(['new', name]);
    });
    reg('strata.showFeatures', async () => {
        const res = await runCliCapture(['features']);
        cliOut.clear();
        cliOut.appendLine(res.stdout || res.stderr);
        cliOut.show(true);
    });
    reg('strata.restartLsp', () => startLsp());
    reg('strata.quickMenu', async () => {
        const picks = [
            { label: '$(play) Run Current File', cmd: 'strata.runFile' },
            { label: '$(beaker) Test Current File', cmd: 'strata.testFile' },
            { label: '$(testing-run-all-icon) Run All Workspace Tests', cmd: 'strata.testAll' },
            { label: '$(tools) Build Current File', cmd: 'strata.buildFile' },
            { label: '$(package) Build Universal (Linux + Windows)', cmd: 'strata.buildUniversal' },
            { label: '$(telescope) Xray Compiler Layers', cmd: 'strata.xrayFile' },
            { label: '$(shield) Verify W^X & STRACAP', cmd: 'strata.verifyFile' },
            { label: '$(terminal) Open Native W^X REPL', cmd: 'strata.repl' },
            { label: '$(refresh) Restart STRATA LSP', cmd: 'strata.restartLsp' }
        ];
        const sel = await vscode.window.showQuickPick(picks, { placeHolder: 'STRATA Actions' });
        if (sel) vscode.commands.executeCommand(sel.cmd);
    });
}

function activate(ctx) {
    outChannel = vscode.window.createOutputChannel('STRATA LSP');
    cliOut = vscode.window.createOutputChannel('STRATA CLI');
    diagCollection = vscode.languages.createDiagnosticCollection('strata');
    statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 100);
    statusBar.command = 'strata.quickMenu';
    ctx.subscriptions.push(outChannel, cliOut, diagCollection, statusBar);

    registerLspProviders(ctx);
    registerTasksAndTests(ctx);
    registerCommands(ctx);

    ctx.subscriptions.push(
        vscode.workspace.onDidOpenTextDocument(doc => {
            if (doc.languageId === 'strata' && doc.uri.scheme === 'file') {
                refreshTestFile(doc);
                if (client && client.ready) {
                    client.notify('textDocument/didOpen', {
                        textDocument: { uri: doc.uri.toString(), languageId: 'strata', version: doc.version, text: doc.getText() }
                    });
                }
            }
        }),
        vscode.workspace.onDidChangeTextDocument(ev => {
            const doc = ev.document;
            if (doc.languageId === 'strata' && doc.uri.scheme === 'file') {
                refreshTestFile(doc);
                if (client && client.ready) {
                    client.notify('textDocument/didChange', {
                        textDocument: { uri: doc.uri.toString(), version: doc.version },
                        contentChanges: [{ text: doc.getText() }]
                    });
                }
            }
        }),
        vscode.workspace.onDidSaveTextDocument(doc => {
            if (doc.languageId === 'strata' && doc.uri.scheme === 'file' && client && client.ready) {
                client.notify('textDocument/didSave', {
                    textDocument: { uri: doc.uri.toString() },
                    text: doc.getText()
                });
            }
        }),
        vscode.workspace.onWillSaveTextDocument(ev => {
            if (ev.document.languageId === 'strata' && cfg().get('format.onSave', false)) {
                ev.waitUntil(vscode.commands.executeCommand('vscode.executeFormatDocumentProvider', ev.document.uri, { tabSize: 4, insertSpaces: true }));
            }
        }),
        vscode.workspace.onDidCloseTextDocument(doc => {
            if (doc.languageId === 'strata' && doc.uri.scheme === 'file' && client && client.ready) {
                client.notify('textDocument/didClose', { textDocument: { uri: doc.uri.toString() } });
                diagCollection.delete(doc.uri);
            }
        }),
        vscode.workspace.onDidChangeConfiguration(ev => {
            if (ev.affectsConfiguration('strata.lsp') || ev.affectsConfiguration('strata.trace')) {
                startLsp();
            }
        })
    );

    vscode.workspace.textDocuments.forEach(refreshTestFile);
    startLsp();
}

async function deactivate() {
    if (client) await client.stop();
}

module.exports = { activate, deactivate };
