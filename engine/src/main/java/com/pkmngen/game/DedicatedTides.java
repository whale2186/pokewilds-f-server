package com.pkmngen.game;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.pkmngen.game.multiplayer.LanSession;
import com.pkmngen.game.util.Json;
import java.util.ArrayDeque;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/** Replays the rendered game's tidal terrain transitions as bounded world edits. */
final class DedicatedTides {
    private static final int BATCH_SIZE = 32;
    private final ArrayDeque<String> remaining = new ArrayDeque<>();
    private Boolean low;

    void tick(LanSession session) {
        LanSession.Value value = session.resource("clock");
        if (value == null || value.json == null) return;
        LanCoop.ClockInfo clock = Json.gson.fromJson(value.json, LanCoop.ClockInfo.class);
        boolean nextLow = TideCycle.lowAt(clock.timeOfDay, clock.dayTimer);
        if (low == null || low != nextLow) {
            low = nextLow;
            remaining.clear();
            // Scan the island only when changing phase (including startup/recovery).
            String from = low ? "_tidalwater" : "_tidaloff";
            for (Map.Entry<String,LanSession.Value> entry : session.resources().entrySet()) {
                if (entry.getKey().startsWith("tile:-1:") && entry.getValue().json != null
                        && entry.getValue().json.contains(from) && update(entry.getValue(), low) != null)
                    remaining.add(entry.getKey());
            }
        }
        if (remaining.isEmpty()) return;
        Map<String,Long> expected = new LinkedHashMap<>();
        Map<String,String> proposed = new LinkedHashMap<>();
        int checked = Math.min(BATCH_SIZE, remaining.size()), bytes = 0;
        for (int i = 0; i < checked; i++) {
            String key = remaining.remove();
            LanSession.Value previous = session.resource(key);
            String next = update(previous, low);
            if (next == null) continue;
            // Retain until observed. If someone changed the tile concurrently,
            // the revision check rejects the group and the next tick re-reads it.
            remaining.add(key);
            int size = next.getBytes(java.nio.charset.StandardCharsets.UTF_8).length * 2 + 256;
            if (!expected.isEmpty() && bytes + size > 220 * 1024) break;
            expected.put(key, previous.revision);
            proposed.put(key, next);
            bytes += size;
        }
        if (!expected.isEmpty()) session.transact(UUID.randomUUID().toString(), expected, proposed);
    }

    private static String update(LanSession.Value value, boolean low) {
        if (value == null || value.json == null) return null;
        JsonObject tile = Json.gson.fromJson(value.json, JsonObject.class);
        JsonElement field = tile == null ? null : tile.get("tileName");
        if (field == null || !field.isJsonPrimitive() || !field.getAsJsonPrimitive().isString()) return null;
        String name = field.getAsString(), next = TideCycle.tileName(name, low);
        if (name.equals(next)) return null;
        tile.addProperty("tileName", next);
        return Json.gson.toJson(tile);
    }
}
