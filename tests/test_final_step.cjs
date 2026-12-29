// Optional browser regression: install playwright-core and set CHROMIUM_PATH
// to a local Chromium executable, then run node --test tests/test_final_step.cjs.
const assert = require('node:assert/strict');
const { test } = require('node:test');
const path = require('node:path');
const { chromium } = require('playwright-core');

function corpus(finalName, finalChanged) {
    return {
        count: 2,
        inputs: { changed: [0, 'input'], unchanged: [1, 'same'] },
        add: [], del: [],
        cmds: [
            {
                opt: 'analysis', cmd: 'analysis', relevant: false, type: 'text',
                output: { changed: [0, 'new analysis'], unchanged: [1, 'same analysis'] },
                expect: { changed: [0, 'old analysis'], unchanged: [1, 'same analysis'] },
                gold: {}, trace: {},
            },
            {
                opt: finalName, cmd: finalName, relevant: true, type: 'text',
                output: { changed: [0, 'new result'], unchanged: [1, 'same result'] },
                expect: { changed: [0, finalChanged ? 'old result' : 'new result'], unchanged: [1, 'same result'] },
                gold: {}, trace: { changed: [0, 'trace'] },
            },
        ],
    };
}

test('defaults to the final available output in each corpus', async () => {
    const browser = await chromium.launch({
        executablePath: process.env.CHROMIUM_PATH,
        args: ['--no-sandbox', '--disable-dev-shm-usage'],
    });
    try {
        const page = await browser.newPage({ viewport: { width: 1200, height: 900 } });
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        const fixture = {
            _step: 25, _page: 0, _pages: 1, _count: 4,
            A: corpus('generate', true),
            B: corpus('format', false),
        };
        // One row has only the analysis output; the missing final step must
        // fall back to the last available data rather than a trace or no tab.
        fixture.A.inputs.partial = [2, 'partial'];
        fixture.A.cmds[0].output.partial = [2, 'partial new'];
        fixture.A.cmds[0].expect.partial = [2, 'partial old'];
        fixture.A.count++;
        fixture._count++;
        await page.route('http://regtest.test/**', async route => {
            const filename = new URL(route.request().url()).pathname.slice(1);
            if (filename === 'callback') {
                const data = new URLSearchParams(route.request().postData());
                const response = data.get('a') === 'init'
                    ? { folder: 'fixture', corpora: ['A', 'B'] }
                    : { state: fixture };
                await route.fulfill({ json: response });
            } else if (filename === 'local.js' || filename === 'local.css') {
                await route.fulfill({ body: '', contentType: filename.endsWith('.js') ? 'text/javascript' : 'text/css' });
            } else {
                await route.fulfill({ path: path.join(__dirname, '../static', filename || 'index.html') });
            }
        });
        await page.goto('http://regtest.test/');
        const row = (name, hash = 'changed') => page.locator('tr[data-corp="' + name + '"][data-hash="' + hash + '"]');
        await row('A').waitFor();
        const selected = async (name, hash) => await row(name, hash).locator('a.nav-link.active').allTextContents();
        assert.deepEqual(await selected('A'), ['generate']);
        assert.deepEqual(await selected('B'), ['format']);
        assert.deepEqual(await selected('A', 'unchanged'), ['generate']);
        assert.deepEqual(await selected('B', 'unchanged'), ['format']);
        assert.deepEqual(await selected('A', 'partial'), ['analysis']);
        assert.equal(await page.locator('.btnSelectTab.active').getAttribute('data-which'), '*FINAL');
        assert.equal(await page.locator('.btnAcceptAllUntil').first().isDisabled(), true);
        await page.locator('.btnSelectTab[data-which="*FIRST"]').click();
        assert.deepEqual(await selected('A'), ['analysis']);
        await page.locator('.btnSelectTab[data-which="*LAST"]').click();
        assert.deepEqual(await selected('A'), ['generate']);
        assert.deepEqual(await selected('B'), ['format']);
        await row('A').locator('a.rt-tab-analysis').click();
        assert.deepEqual(await selected('A'), ['analysis']);
        await page.locator('.btnSelectTab[data-which="*FINAL"]').click();
        assert.deepEqual(await selected('A'), ['generate']);
        assert.deepEqual(await selected('B'), ['format']);
        await page.locator('.btnSelectTab[data-which="analysis"]').click();
        assert.deepEqual(await selected('A'), ['analysis']);
        assert.equal(await page.locator('.btnAcceptAllUntil').first().isDisabled(), false);
        // When only intermediate commands change, final output remains the
        // default even without changed-result rows.
        fixture.A.cmds[1].expect.changed = [0, 'new result'];
        await page.reload();
        await row('A').waitFor();
        assert.deepEqual(await selected('A'), ['generate']);
        assert.deepEqual(await selected('B'), ['format']);
        assert.deepEqual(await selected('A', 'partial'), ['analysis']);

        // Preserve the existing named step override where provided.
        fixture._step = 'analysis';
        await page.reload();
        await row('A').waitFor();
        assert.deepEqual(await selected('A'), ['analysis']);
        assert.deepEqual(await selected('B'), ['analysis']);
        assert.deepEqual(errors, []);
    } finally {
        await browser.close();
    }
});
