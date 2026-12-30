// Optional browser regression: install playwright-core and set CHROMIUM_PATH
// to a local Chromium executable, then run node --test tests/test_lu_escapes.cjs.
const assert = require('node:assert/strict');
const { test } = require('node:test');
const path = require('node:path');
const { chromium } = require('playwright-core');

async function openPage(browser) {
    const page = await browser.newPage();
    await page.route('http://regtest.test/**', async route => {
        const filename = new URL(route.request().url()).pathname.slice(1);
        if (filename === 'callback') {
            const data = new URLSearchParams(route.request().postData());
            const response = data.get('a') === 'init'
                ? { folder: 'fixture', corpora: [] }
                : { state: { _step: 0, _page: 0, _pages: 1, _count: 0 } };
            await route.fulfill({ json: response });
        } else if (filename === 'local.js' || filename === 'local.css') {
            await route.fulfill({ body: '', contentType: filename.endsWith('.js') ? 'text/javascript' : 'text/css' });
        } else {
            await route.fulfill({ path: path.join(__dirname, '../static', filename || 'index.html') });
        }
    });
    await page.goto('http://regtest.test/');
    return page;
}

test('splits the readings of a lexical unit that contains an escape', async () => {
    const browser = await chromium.launch({
        executablePath: process.env.CHROMIUM_PATH,
        args: ['--no-sandbox', '--disable-dev-shm-usage'],
    });
    try {
        const page = await openPage(browser);
        const split = (lu) => page.evaluate(l => tokenize_lu(l), lu);

        assert.deepEqual(await split('^plain/x<n>/y<vblex>$'), ['^plain', '/x<n>', '/y<vblex>$']);
        // A backslash escapes the character after it and nothing more, so the
        // readings that follow one still have to be split apart.
        assert.deepEqual(await split('^a\\/b/x<n>/y<vblex>$'), ['^a\\/b', '/x<n>', '/y<vblex>$']);
        assert.deepEqual(await split('^cost\\$/cost<n>/cost<vblex>$'), ['^cost\\$', '/cost<n>', '/cost<vblex>$']);
        // An escaped backslash does not escape the slash behind it either.
        assert.deepEqual(await split('^a\\\\/x<n>$'), ['^a\\\\', '/x<n>$']);

        // The reading-level diff is what the escape used to cost the user: a
        // unit with an escape in it was shown as wholly removed and re-added,
        // instead of marking up only the reading that differs.
        const diff = await page.evaluate(([expected, got]) => diff_lus(
            { removed: true, value: [expected] },
            { added: true, value: [got] }
        ), ['^a\\/b/x<n>/y<vblex>$', '^a\\/b/x<n>/y<adj>$']);
        assert.match(diff, /<del>\/y&lt;vblex&gt;\$<\/del><ins>\/y&lt;adj&gt;\$<\/ins>/);
        assert.equal((diff.match(/<del>/g) || []).length, 1);
    } finally {
        await browser.close();
    }
});
