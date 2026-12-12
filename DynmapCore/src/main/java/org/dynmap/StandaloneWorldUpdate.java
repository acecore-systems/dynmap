package org.dynmap;

import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import java.util.function.BiPredicate;
import java.util.function.LongSupplier;

import org.dynmap.utils.BufferOutputStream;
import org.dynmap.web.Json;
import org.json.simple.JSONObject;

/** A snapshot queued in capture order and serialized by the standalone file writer. */
final class StandaloneWorldUpdate extends BufferOutputStream {
    private JSONObject update;
    private String body;

    StandaloneWorldUpdate(JSONObject update) {
        this.update = new JSONObject(update);
    }

    private void serialize() {
        if (update == null) return;

        Object timestamp = update.get("timestamp");
        if (timestamp instanceof Long) {
            JSONObject fields = new JSONObject(update);
            fields.remove("timestamp");
            body = Json.stringifyJson(fields);
            write(("{\"timestamp\": " + timestamp + (fields.isEmpty() ? "" : ",")).getBytes(StandardCharsets.UTF_8));
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            write(bytes, 1, bytes.length - 1);
        } else {
            write(Json.stringifyJson(update).getBytes(StandardCharsets.UTF_8));
        }
        update = null;
    }

    static final class Writer {
        private final Map<String, Published> published = new HashMap<>();
        private final BiPredicate<String, BufferOutputStream> writeFile;
        private final LongSupplier clock;
        private final long refreshNanos;

        Writer(BiPredicate<String, BufferOutputStream> writeFile, LongSupplier clock, long refreshMillis) {
            this.writeFile = writeFile;
            this.clock = clock;
            this.refreshNanos = TimeUnit.MILLISECONDS.toNanos(refreshMillis);
        }

        boolean write(String filename, BufferOutputStream content) {
            if (!(content instanceof StandaloneWorldUpdate)) {
                published.remove(filename);
                return writeFile.test(filename, content);
            }

            StandaloneWorldUpdate snapshot = (StandaloneWorldUpdate) content;
            snapshot.serialize();
            Published previous = published.get(filename);
            if (previous != null && previous.body.equals(snapshot.body) &&
                    clock.getAsLong() - previous.at < refreshNanos) {
                return true;
            }

            // A failed request may have reached storage. The previous value can no longer be assumed.
            published.remove(filename);
            if (!writeFile.test(filename, snapshot)) return false;
            if (snapshot.body != null) published.put(filename, new Published(snapshot.body, clock.getAsLong()));
            return true;
        }
    }

    private static final class Published {
        final String body;
        final long at;

        Published(String body, long at) {
            this.body = body;
            this.at = at;
        }
    }
}
