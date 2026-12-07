const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const staticDir = path.join(__dirname, '..', 'static');
const read = name => fs.readFileSync(path.join(staticDir, name), 'utf8');

function element() {
    return {
        style: {},
        children: [],
        classList: { add() {}, remove() {} },
        appendChild(child) { this.children.push(child); },
        addEventListener(event, callback) { this[event] = callback; },
        querySelector() { return element(); },
    };
}

function createContext() {
    const elements = new Map();
    const context = vm.createContext({
        console,
        document: {
            getElementById(id) {
                if (!elements.has(id)) elements.set(id, element());
                return elements.get(id);
            },
            createElement: element,
        },
        window: { location: {} },
        requestAnimationFrame() {},
    });
    vm.runInContext(read('draw.js'), context);
    return { context, elements };
}

test('live rarity is independent of blockchain, while mining badge is not', () => {
    const { context, elements } = createContext();
    const html = read('index.html');
    const helper = html.slice(html.indexOf('    function applyRecordingRarity('), html.indexOf('    function buildGrid('));
    const postcard = html.slice(html.indexOf('    function showPostcard('), html.indexOf('    let dismissPostcard'));
    Object.assign(context, {
        state: { blockchainEnabled: false, minedIds: new Set(['ab0cde']) },
        postcardDate: element(),
        postcardOverlay: element(),
        postcardTimer: element(),
        postcardTimeout: null,
        setInterval() { return 1; },
        clearInterval() {},
    });
    vm.runInContext(helper + postcard, context);

    const cell = element();
    context.applyRecordingRarity(cell, { id: 'ab0cde' });
    assert.equal(cell.children[0].textContent, 'Uncommon');
    context.showPostcard([], 'ab0cde');
    assert.equal(elements.get('postcard-rarity').textContent, 'Uncommon — 1 nolla');
    assert.ok(elements.get('postcard-frame').style.borderColor);

    context.state.blockchainEnabled = true;
    const minedCell = element();
    context.applyRecordingRarity(minedCell, { id: 'ab0cde' });
    assert.equal(minedCell.children[0].textContent, '⛏️ Uncommon');
});

async function loadHall(recordings, status = 200, blockchainEnabled = false, blocks = []) {
    const { context, elements } = createContext();
    const errors = [];
    const requests = [];
    const blockchainLinks = [element(), element()];
    context.console = { error: (...args) => errors.push(args) };
    context.document.querySelectorAll = () => blockchainLinks;
    context.localStorage = { getItem: () => blockchainEnabled ? 'true' : null };
    context.fetch = async url => {
        requests.push(url);
        return {
            ok: status === 200,
            status,
            json: async () => url === '/api/recordings'
                ? recordings
                : url === '/api/blockchain/nfts'
                    ? blocks
                    : { points: [{ x: 1, y: 1 }, { x: 2, y: 2 }], duration: 10 },
        };
    };
    vm.runInContext(read('recording.js'), context);
    vm.runInContext(read('navigation.js'), context);
    const html = read('halloffame.html');
    const script = html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
    await vm.runInContext(script, context);
    return { context, elements, errors, requests, blockchainLinks };
}

test('hall ranks all recordings by actual zeros, then age, with separate daily limits', async () => {
    const today = new Date();
    today.setHours(12, 0, 0, 0);
    const now = Math.floor(today.getTime() / 1000);
    const yesterday = now - 86400;
    const rows = [
        { id: '000000', timestamp: yesterday },
        { id: '000001', timestamp: now },
        { id: 'abc000', timestamp: now - 10 },
        { id: '0ab0c0', timestamp: now - 20 },
        ...Array.from({ length: 22 }, (_, i) => ({ id: `abcdef${i}`, timestamp: now })),
    ];
    const { context, elements } = await loadHall(rows);
    const all = elements.get('nft-grid').children;
    const dailyCards = elements.get('today-grid').children;
    assert.equal(all.length, 20);
    assert.equal(dailyCards.length, 10);
    assert.match(all[0].innerHTML, /000000[\s\S]*6 zeros/);
    assert.match(all[1].innerHTML, /000001/);
    assert.match(all[2].innerHTML, /0ab0c0/);
    assert.match(all[3].innerHTML, /abc000/);
    assert.match(dailyCards[0].innerHTML, /000001/);
    all[0].click();
    assert.equal(context.window.location.href, '/browse?id=000000');
});

test('hall shows block numbers only for mined recordings when blockchain mode is enabled', async () => {
    const now = Math.floor(Date.now() / 1000);
    const recordings = [{ id: 'ab0cde', timestamp: now }, { id: 'abcdef', timestamp: now }];
    const blocks = [{ recording_id: 'ab0cde', block_index: 42 }];

    const disabled = await loadHall(recordings, 200, false, blocks);
    assert.ok(!disabled.requests.includes('/api/blockchain/nfts'));
    assert.doesNotMatch(disabled.elements.get('nft-grid').children[0].innerHTML, /Block #/);

    const enabled = await loadHall(recordings, 200, true, blocks);
    assert.ok(enabled.requests.includes('/api/blockchain/nfts'));
    for (const grid of ['today-grid', 'nft-grid']) {
        const cards = enabled.elements.get(grid).children;
        assert.match(cards[0].innerHTML, /Block #42/);
        assert.doesNotMatch(cards[1].innerHTML, /Block #/);
    }
});

test('recordings and hall navigation follow the blockchain setting', async () => {
    for (const page of ['halloffame.html', 'browse.html']) {
        const html = read(page);
        assert.match(html, /href="\/blockchain" class="bc-only" hidden/);
        assert.match(html, /href="\/wallet" class="bc-only" hidden/);
        assert.match(html, /<script src="\/static\/navigation\.js"><\/script>/);
        assert.match(html, /applyBlockchainNavigation\(\)/);
    }

    const disabled = await loadHall([]);
    assert.ok(disabled.blockchainLinks.every(link => link.hidden));
    const enabled = await loadHall([], 200, true);
    assert.ok(enabled.blockchainLinks.every(link => !link.hidden));
});

test('hall shows empty states and reports failed requests', async () => {
    const empty = await loadHall([]);
    assert.equal(empty.elements.get('today-empty').style.display, 'block');
    assert.equal(empty.elements.get('empty').style.display, 'block');

    const failed = await loadHall([], 503);
    assert.equal(failed.elements.get('load-error').style.display, 'block');
    assert.equal(failed.errors.length, 1);
});
