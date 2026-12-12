const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = readFileSync(path.join(__dirname,
    '../../DynmapCore/src/main/resources/extracted/web/js/map.js'), 'utf8');

function fixture(writeInterval = 60000) {
    const requests = [];
    const events = [];
    let now = 100000;
    const jquery = () => ({ trigger: (name, args) => events.push([name, args]) });
    jquery.each = (items, visit) => Object.entries(items).forEach(([key, value]) => visit(key, value));
    jquery.getJSON = (url, ok, fail) => requests.push({ url, ok, fail });
    const context = {
        $: jquery,
        Date: class extends Date { static now() { return now; } },
        document: { visibilityState: 'visible' },
        setTimeout() {},
        swtch(type, cases) { if (cases[type]) cases[type](); },
    };
    vm.runInNewContext(source, context);
    const map = Object.assign(Object.create(context.DynMap.prototype), {
        options: {
            url: { update: 'updates/{world}.json?_={timestamp}#map' },
            updaterate: 2000,
            'standalone-writeinterval': writeInterval,
            confighash: 1,
            jsonfile: true,
        },
        world: { name: 'first' },
        lasttimestamp: 0,
        alertbox: { hide() {} },
        playerfield: { text() {} },
        maptype: { options: {} },
        updateBackground() {},
    });
    return {
        events,
        map,
        poll() {
            map.update();
            return requests.shift();
        },
        advance(ms) { now += ms; },
    };
}

function snapshot(timestamp, servertime = 500, updates = []) {
    return { timestamp, servertime, confighash: 1, currentcount: 0, players: [], updates };
}

test('an unchanged snapshot gets a fresh polling URL and resyncs clocks without replaying events', () => {
    const { poll, events, advance, map } = fixture();
    const update = snapshot(120, 500, [{ timestamp: 115, type: 'chat' }]);
    const initial = poll();
    assert.equal(initial.url, 'updates/first.json?_=0&dynmap-poll=1#map');
    initial.ok(update);
    assert.equal(events.filter(([name]) => name === 'worldupdate').length, 1);

    advance(2000);
    const failed = poll();
    assert.equal(failed.url, 'updates/first.json?_=120&dynmap-poll=1#map');
    failed.fail();
    assert.equal(map.lasttimestamp, 120);

    advance(58000);
    events.length = 0;
    const refreshed = poll();
    assert.equal(refreshed.url, 'updates/first.json?_=120&dynmap-poll=2#map');
    refreshed.ok(update);
    assert.deepEqual(events.map(([name]) => name), ['worldupdating', 'worldtimeupdated']);
    assert.equal(map.missedupdates, 0);
    assert.equal(events[1][1][0].servertime, 500);
});

test('switching to an older world snapshot refreshes its view without moving the event cursor back', () => {
    const { poll, events, map } = fixture();
    const first = map.world;
    const firstSnapshot = snapshot(120, 500, [{ timestamp: 115, type: 'chat' }]);
    poll().ok(firstSnapshot);
    const oldRequest = poll();
    map.world = { name: 'second' };
    oldRequest.ok(snapshot(130, 800));
    assert.equal(map.servertime, 500);

    poll().ok(snapshot(10, 20000));
    assert.equal(map.servertime, 20000);
    assert.equal(map.lasttimestamp, 120);

    map.world = first;
    poll().ok(firstSnapshot);
    assert.equal(map.servertime, 500);
    assert.equal(events.filter(([name]) => name === 'worldupdate').length, 1);
});

test('world switches still update the display when the two snapshots have the same timestamp', () => {
    const { poll, map } = fixture();
    poll().ok(snapshot(120, 500));
    map.world = { name: 'second' };
    poll().ok(snapshot(120, 20000));
    assert.equal(map.servertime, 20000);
});

test('existing storage modes keep their update URL and error retry behavior', () => {
    const { poll, map } = fixture(0);
    const pending = poll();
    assert.equal(pending.url, 'updates/first.json?_=0#map');
    pending.fail();
    assert.equal(map.lasttimestamp, -1);
});
