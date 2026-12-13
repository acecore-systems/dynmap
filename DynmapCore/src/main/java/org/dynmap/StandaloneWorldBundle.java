package org.dynmap;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.regex.Pattern;

import org.dynmap.utils.BufferOutputStream;
import org.dynmap.web.Json;
import org.json.simple.JSONObject;

/** The individual public world JSON bodies captured in one publication cycle. */
final class StandaloneWorldBundle extends BufferOutputStream {
    static final String PREFIX = "_dynmap-world-bundle/";
    static final int MAX_BYTES = 512 * 1024;
    static final int MAX_WORLDS = 64;
    private static final int TRIAL_CYCLES = 10;
    static final long MIN_INTERVAL_MS = 1000;
    static final long MAX_INTERVAL_MS = 60000;
    private static final Pattern WORLD = Pattern.compile("[A-Za-z0-9_.-]{1,128}");
    private static final Pattern GENERATION = Pattern.compile("[A-Za-z0-9_-]{8,48}");
    private static final byte[] UNAVAILABLE = "{\"version\":1,\"unavailable\":true}".getBytes(StandardCharsets.UTF_8);

    private Map<String, JSONObject> worlds;
    private final long capturedAt;
    private final long interval;
    private boolean encoded;
    private boolean available;

    StandaloneWorldBundle(Map<String, JSONObject> worlds, long capturedAt, long interval) {
        this.worlds = worlds == null ? null : new LinkedHashMap<>(worlds);
        this.capturedAt = capturedAt;
        this.interval = interval;
    }

    static boolean eligibleWorld(String name, boolean protectedWorld, JSONObject update) {
        return !protectedWorld && !update.containsKey("protected")
                && WORLD.matcher(name).matches() && !"config".equals(name) && !"webchat".equals(name);
    }

    static String fileFor(String generation) {
        return GENERATION.matcher(generation).matches() ? PREFIX + generation + ".json" : null;
    }

    static final class Trial {
        private final AtomicInteger remaining;

        Trial(Path dataFolder, String generation) {
            remaining = new AtomicInteger(claimTrial(dataFolder, generation) ? TRIAL_CYCLES : 0);
        }

        boolean nextCapture() {
            return remaining.getAndUpdate(count -> Math.max(0, count - 1)) > 0;
        }
    }

    private static boolean claimTrial(Path dataFolder, String generation) {
        if (fileFor(generation) == null) return false;
        Path trials = dataFolder.resolve("world-bundle-trials");
        try {
            try {
                Files.createDirectory(trials);
            } catch (FileAlreadyExistsException exists) {
                if (!Files.isDirectory(trials, LinkOption.NOFOLLOW_LINKS)) throw exists;
            }
            Files.createFile(trials.resolve(generation));
            return true;
        } catch (FileAlreadyExistsException alreadyClaimed) {
            return false;
        } catch (IOException failed) {
            Log.warning("Unable to record standalone world bundle trial; keeping individual publication");
            return false;
        }
    }

    boolean encode() {
        if (encoded) return available;
        encoded = true;
        Map<String, JSONObject> snapshots = worlds;
        worlds = null;
        if (snapshots == null || snapshots.size() > MAX_WORLDS || interval < MIN_INTERVAL_MS || interval > MAX_INTERVAL_MS) {
            return unavailable();
        }

        writeText("{\"version\":1,\"capturedAt\":" + capturedAt + ",\"intervalMs\":" + interval + ",\"worlds\":{");
        boolean first = true;
        for (Map.Entry<String, JSONObject> world : snapshots.entrySet()) {
            if (!eligibleWorld(world.getKey(), false, world.getValue())) return unavailable();
            String body = Json.stringifyJson(world.getValue());
            if (body.length() > MAX_BYTES - len) return unavailable();
            byte[] entry = ((first ? "" : ",") + Json.stringifyJson(world.getKey()) + ":" + Json.stringifyJson(body))
                    .getBytes(StandardCharsets.UTF_8);
            if (entry.length > MAX_BYTES - len - 2) return unavailable();
            write(entry);
            first = false;
        }
        writeText("}}");
        available = true;
        return available;
    }

    private void writeText(String value) {
        write(value.getBytes(StandardCharsets.UTF_8));
    }

    private boolean unavailable() {
        reset();
        write(UNAVAILABLE);
        return false;
    }
}
