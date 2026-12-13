package org.dynmap;

import static org.junit.Assert.*;

import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;

import org.dynmap.web.Json;
import org.json.simple.JSONObject;
import org.json.simple.parser.JSONParser;
import org.junit.Test;
import org.junit.Rule;
import org.junit.rules.TemporaryFolder;

@SuppressWarnings("unchecked")
public class StandaloneWorldBundleTest {
    private static final long NOW = 1797132710000L;

    @Rule public TemporaryFolder data = new TemporaryFolder();

    private JSONObject update(long time, boolean storm) {
        JSONObject snapshot = new JSONObject();
        snapshot.put("timestamp", NOW);
        snapshot.put("servertime", time);
        snapshot.put("hasStorm", storm);
        snapshot.put("isThundering", false);
        snapshot.put("players", Collections.singletonList(Collections.singletonMap("name", "地図")));
        snapshot.put("updates", Collections.singletonList(Collections.singletonMap("message", "\"会話\"\n")));
        return snapshot;
    }

    private static String payload(StandaloneWorldBundle bundle) {
        return new String(bundle.buf, 0, bundle.len, StandardCharsets.UTF_8);
    }

    @Test
    public void oneBundleContainsThreeExactSnapshotBodies() throws Exception {
        Map<String, JSONObject> worlds = new LinkedHashMap<>();
        worlds.put("world", update(19374, true));
        worlds.put("world_nether", update(8727, false));
        worlds.put("world_the_end", update(8727, false));
        StandaloneWorldBundle bundle = new StandaloneWorldBundle(worlds, NOW, 60000);
        assertTrue(bundle.encode());
        String body = payload(bundle);
        assertTrue(bundle.encode()); // Retry uses the same capture, not a new time.
        assertEquals(body, payload(bundle));
        JSONObject result = (JSONObject) new JSONParser().parse(body);
        assertEquals(1L, result.get("version"));
        assertEquals(NOW, result.get("capturedAt"));
        assertEquals(60000L, result.get("intervalMs"));
        Map<String, String> included = (Map<String, String>) result.get("worlds");
        assertEquals(worlds.keySet(), included.keySet());
        for (Map.Entry<String, JSONObject> world : worlds.entrySet()) {
            assertEquals(Json.stringifyJson(world.getValue()), included.get(world.getKey()));
        }
    }

    @Test
    public void optInGenerationAndEligibilityDoNotIncludePrivateWorldsOrReservedNames() {
        JSONObject publicUpdate = update(0, false);
        assertTrue(StandaloneWorldBundle.eligibleWorld("world_the_end", false, publicUpdate));
        assertFalse(StandaloneWorldBundle.eligibleWorld("config", false, publicUpdate));
        assertFalse(StandaloneWorldBundle.eligibleWorld("webchat", false, publicUpdate));
        assertFalse(StandaloneWorldBundle.eligibleWorld("world/nested", false, publicUpdate));
        assertFalse(StandaloneWorldBundle.eligibleWorld("world", true, publicUpdate));
        publicUpdate.put("protected", true);
        assertFalse(StandaloneWorldBundle.eligibleWorld("world", false, publicUpdate));
        assertEquals("_dynmap-world-bundle/sigen-test-01.json", StandaloneWorldBundle.fileFor("sigen-test-01"));
        assertNull(StandaloneWorldBundle.fileFor("../../world"));
        assertNull(StandaloneWorldBundle.fileFor(""));
    }

    @Test
    public void oversizePrivateOrUnsupportedCaptureProducesOnlyAnUnavailableMarker() {
        JSONObject giant = update(0, false);
        // Escaping the nested snapshot must count against the byte cap too.
        giant.put("message", String.join("", Collections.nCopies(80000, "地")));
        Map<String, JSONObject> many = new LinkedHashMap<>();
        for (int i = 0; i <= StandaloneWorldBundle.MAX_WORLDS; i++) many.put("world" + i, update(i, false));
        StandaloneWorldBundle[] invalid = {
                new StandaloneWorldBundle(Collections.singletonMap("world", giant), NOW, 60000),
                new StandaloneWorldBundle(many, NOW, 60000),
                new StandaloneWorldBundle(null, NOW, 60000),
                new StandaloneWorldBundle(Collections.singletonMap("world", update(0, false)), NOW, 61000)
        };
        for (StandaloneWorldBundle bundle : invalid) {
            assertFalse(bundle.encode());
            assertFalse(bundle.encode());
            assertEquals("{\"version\":1,\"unavailable\":true}", payload(bundle));
        }
    }

    @Test
    public void aTrialGenerationAttemptsTenCapturesAndDoesNotRestart() {
        StandaloneWorldBundle.Trial trial = new StandaloneWorldBundle.Trial(data.getRoot().toPath(), "trial-2026");
        for (int i = 0; i < 10; i++) assertTrue(trial.nextCapture());
        assertFalse(trial.nextCapture());
        assertFalse(trial.nextCapture());
        assertFalse(new StandaloneWorldBundle.Trial(data.getRoot().toPath(), "trial-2026").nextCapture());
        assertTrue(new StandaloneWorldBundle.Trial(data.getRoot().toPath(), "second-trial").nextCapture());
        assertFalse(new StandaloneWorldBundle.Trial(data.getRoot().toPath(), "../trial").nextCapture());
    }
}
