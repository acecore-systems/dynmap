package org.dynmap;

import static org.junit.Assert.assertEquals;

import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Queue;
import java.util.concurrent.TimeUnit;

import org.dynmap.utils.BufferOutputStream;
import org.dynmap.utils.RetryingFileQueue;
import org.json.simple.JSONObject;
import org.json.simple.parser.JSONParser;
import org.json.simple.parser.ParseException;
import org.junit.Test;

public class StandaloneWorldUpdateTest {
    private final List<String> attempts = new ArrayList<>();
    private long nowMillis;
    private final StandaloneWorldUpdate.Writer writer = new StandaloneWorldUpdate.Writer(
            (name, content) -> attempts.add(read(content)), () -> TimeUnit.MILLISECONDS.toNanos(nowMillis), 300000);

    @Test
    public void publishesTwelveOfSixtyMinuteSnapshotsWhenTheWholeWorldPayloadIsUnchanged() throws Exception {
        for (int minute = 0; minute < 60; minute++) {
            nowMillis = minute * 60000L;
            writer.write("world", snapshot(nowMillis, -1));
        }
        assertEquals(12, attempts.size());
        assertEquals(3300000L, parse(attempts.get(11)).get("timestamp"));
        assertEquals(-1L, parse(attempts.get(11)).get("servertime"));
    }

    @Test
    public void publishesAllSixtyMinuteSnapshotsWhenWorldTimeAdvances() {
        for (int minute = 0; minute < 60; minute++) {
            nowMillis = minute * 60000L;
            writer.write("world", snapshot(nowMillis, minute * 1200 % 24000));
        }
        assertEquals(60, attempts.size());
    }

    @Test
    @SuppressWarnings("unchecked")
    public void weatherPlayersConfigurationAndTheEventWindowAreNeverIgnored() throws Exception {
        JSONObject data = update(0, 2400);
        writer.write("world", new StandaloneWorldUpdate(data));
        data.put("hasStorm", true);
        writer.write("world", new StandaloneWorldUpdate(data));
        data.put("isThundering", true);
        writer.write("world", new StandaloneWorldUpdate(data));
        data.put("players", Arrays.asList(Collections.singletonMap("account", "player")));
        data.put("currentcount", 1L);
        writer.write("world", new StandaloneWorldUpdate(data));
        data.put("players", Arrays.asList(Collections.singletonMap("x", 30.5)));
        writer.write("world", new StandaloneWorldUpdate(data));
        data.put("confighash", 8L);
        writer.write("world", new StandaloneWorldUpdate(data));
        Client.Tile tile = new Client.Tile("flat/0_0/0_0.png");
        tile.timestamp = 5;
        Client.ChatMessage chat = new Client.ChatMessage("player", "chat", "player", "hello", "player");
        chat.timestamp = 6;
        data.put("updates", Arrays.asList(tile, chat));
        writer.write("world", new StandaloneWorldUpdate(data));
        chat.timestamp++;
        writer.write("world", new StandaloneWorldUpdate(data));
        data.put("updates", Collections.emptyList());
        writer.write("world", new StandaloneWorldUpdate(data));

        assertEquals(9, attempts.size());
        List<?> events = (List<?>) parse(attempts.get(6)).get("updates");
        assertEquals("tile", ((JSONObject) events.get(0)).get("type"));
        assertEquals(6L, ((JSONObject) events.get(1)).get("timestamp"));
        assertEquals(7L, ((JSONObject) ((List<?>) parse(attempts.get(7)).get("updates")).get(1)).get("timestamp"));
        assertEquals(Collections.emptyList(), parse(attempts.get(8)).get("updates"));
    }

    @Test
    public void retriesAnUnchangedSnapshotAfterAWriteFailure() throws Exception {
        StandaloneWorldUpdate.Writer unreliableWriter = new StandaloneWorldUpdate.Writer((name, bytes) -> {
            attempts.add(read(bytes));
            return attempts.size() > 1;
        }, () -> 0, 300000);
        Queue<Runnable> jobs = new ArrayDeque<>();
        RetryingFileQueue queue = new RetryingFileQueue(unreliableWriter::write, (task, delay) -> jobs.add(task), name -> {});

        queue.enqueue("world", snapshot(1000, -1));
        jobs.remove().run();
        jobs.remove().run();
        queue.enqueue("world", snapshot(2000, -1));
        jobs.remove().run();

        assertEquals(2, attempts.size());
        assertEquals(attempts.get(0), attempts.get(1));
        assertEquals(1000L, parse(attempts.get(1)).get("timestamp"));
    }

    @Test
    public void triesTheLatestSnapshotWhenAnUncertainWriteRevertsToThePreviousValue() throws Exception {
        StandaloneWorldUpdate.Writer unreliableWriter = new StandaloneWorldUpdate.Writer((name, bytes) -> {
            attempts.add(read(bytes));
            return attempts.size() != 2;
        }, () -> 0, 300000);
        Queue<Runnable> jobs = new ArrayDeque<>();
        RetryingFileQueue queue = new RetryingFileQueue(unreliableWriter::write, (task, delay) -> jobs.add(task), name -> {});

        queue.enqueue("world", snapshot(1000, 100));
        jobs.remove().run();
        queue.enqueue("world", snapshot(2000, 200));
        jobs.remove().run();
        queue.enqueue("world", snapshot(3000, 100));
        jobs.remove().run();
        queue.enqueue("world", snapshot(4000, 100));
        jobs.remove().run();

        assertEquals(3, attempts.size());
        assertEquals(3000L, parse(attempts.get(2)).get("timestamp"));
        assertEquals(100L, parse(attempts.get(2)).get("servertime"));
    }

    @Test
    public void aNewWorldAndAWriterRestartPublishAnInitialSnapshot() {
        writer.write("first", snapshot(1000, 100));
        writer.write("second", snapshot(1000, 100));
        StandaloneWorldUpdate.Writer restarted = new StandaloneWorldUpdate.Writer(
                (name, content) -> attempts.add(read(content)), () -> 0, 300000);
        restarted.write("first", snapshot(2000, 100));
        assertEquals(3, attempts.size());
    }

    private static StandaloneWorldUpdate snapshot(long timestamp, long worldTime) {
        return new StandaloneWorldUpdate(update(timestamp, worldTime));
    }

    @SuppressWarnings("unchecked")
    private static JSONObject update(long timestamp, long worldTime) {
        JSONObject json = new JSONObject();
        json.put("timestamp", timestamp);
        json.put("servertime", worldTime);
        json.put("updates", Collections.emptyList());
        json.put("players", Collections.emptyList());
        json.put("hasStorm", false);
        json.put("isThundering", false);
        return json;
    }

    private static JSONObject parse(String json) throws ParseException {
        return (JSONObject) new JSONParser().parse(json);
    }

    private static String read(BufferOutputStream content) {
        return new String(content.buf, 0, content.len, StandardCharsets.UTF_8);
    }
}
