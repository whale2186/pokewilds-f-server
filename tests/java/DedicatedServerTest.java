package com.pkmngen.game;

import com.pkmngen.game.multiplayer.LanSession;
import com.pkmngen.game.util.Json;
import java.nio.file.*;
import java.util.*;

/** Connects to a real headless authority, edits shared terrain, then verifies restart persistence. */
public final class DedicatedServerTest {
    private static final String PLACED = "pokemon:restart-placement-fixture";
    private static final String PROFILE_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";

    public static void main(String[] args) throws Exception {
        // Same endpoint/name parsing used by Game.joinCoop from both menus.
        LanOptions options = LanOptions.forJoin("127.0.0.1:" + args[0], "test-player");
        try (LanSession client = LanSession.join(options.address, options.port, options.name, PROFILE_ID)) {
            LanCoop.WorldInfo world = Json.gson.fromJson(client.bootstrap(), LanCoop.WorldInfo.class);
            LanCoop.validateWorld(world);
            if (!world.dedicated) throw new AssertionError("Not dedicated");
            if (args.length > 1 && args[1].equals("probe")) {
                if (client.resources().size() < 100) throw new AssertionError("Missing world terrain");
                LanSession.Value clock = client.resources().get("clock");
                Thread.sleep(2200);
                if (!client.isConnected()) throw new AssertionError("Server disconnected");
                if (client.resources().get("clock").revision <= clock.revision) throw new AssertionError("Clock stalled");
            } else if (args.length > 1 && args[1].equals("verify")) {
                LanSession.Pose saved = client.peers().get(client.id());
                if (!client.hasSavedPosition() || saved.x != 16 || saved.y != 16 || saved.layer != -1 || !saved.direction.equals("left"))
                    throw new AssertionError("Player pose lost on dedicated restart");
                if (!"persisted".equals(Json.gson.fromJson(client.resources().get("tile:-1:0:0").json, Network.TileData.class).message))
                    throw new AssertionError("Edit lost on restart");
                LanSession.Value placed = client.resource(PLACED);
                if (placed == null || placed.json == null) throw new AssertionError("Dropped Pokémon lost on dedicated restart");
                LanCoop.CreatureInfo recovered = Json.gson.fromJson(placed.json, LanCoop.CreatureInfo.class);
                if (!PROFILE_ID.equals(recovered.data.lanOwnerId) || recovered.data.position.x != 16 || recovered.data.position.y != 16)
                    throw new AssertionError("Dropped Pokémon changed owner or position across dedicated restart");
                Path captured = Paths.get("captured-key.txt");
                if (Files.exists(captured)) {
                    LanSession.Value value = client.resources().get(new String(Files.readAllBytes(captured), java.nio.charset.StandardCharsets.UTF_8));
                    if (value != null && value.json != null) throw new AssertionError("Captured creature returned on restart");
                }
            } else {
                placePlayer(client, world.mapId, -1, 0, 0, "down");
                LanSession.Value value = client.resources().get("tile:-1:0:0");
                Network.TileData tile = Json.gson.fromJson(value.json, Network.TileData.class);
                tile.message = "persisted";
                String tx = UUID.randomUUID().toString();
                client.transact(tx, Collections.singletonMap("tile:-1:0:0", value.revision), Collections.singletonMap("tile:-1:0:0", Json.gson.toJson(tile)));
                long deadline = System.nanoTime() + 5_000_000_000L;
                boolean accepted = false;
                while (System.nanoTime() < deadline) {
                    LanSession.TransactionResult result = client.drainTransactions().get(tx);
                    if (result != null) { accepted = result.accepted; break; }
                    Thread.sleep(10);
                }
                if (!accepted) throw new AssertionError("Edit not accepted");
                for (Map.Entry<String, LanSession.Value> entry : client.resources().entrySet()) if (entry.getKey().startsWith("pokemon:") && entry.getValue().json != null) {
                    LanCoop.CreatureInfo info = Json.gson.fromJson(entry.getValue().json, LanCoop.CreatureInfo.class);
                    boolean reserved=false;
                    for(int attempt=0;attempt<4 && !reserved;attempt++) {
                        LanSession.Value latest=client.resource(entry.getKey());
                        info=Json.gson.fromJson(latest.json,LanCoop.CreatureInfo.class);
                        placePlayer(client, world.mapId, info.layer, info.data.position.x, info.data.position.y, "down");
                        info.encounterOwner=client.id();
                        String reservation=UUID.randomUUID().toString();
                        client.transact(reservation,Collections.singletonMap(entry.getKey(),latest.revision),Collections.singletonMap(entry.getKey(),Json.gson.toJson(info)));
                        long until=System.nanoTime()+5_000_000_000L;
                        while(System.nanoTime()<until) {
                            LanSession.TransactionResult result=client.takeTransactionResult(reservation);
                            if(result!=null) { reserved=result.accepted;break; }
                            Thread.sleep(10);
                        }
                    }
                    if(!reserved) throw new AssertionError("Could not reserve capture fixture");
                    String capture = UUID.randomUUID().toString();
                    LanSession.Value current = client.resources().get(entry.getKey());
                    client.transact(capture, Collections.singletonMap(entry.getKey(), current.revision), Collections.singletonMap(entry.getKey(), (String)null));
                    deadline = System.nanoTime() + 5_000_000_000L;
                    boolean captured = false;
                    while (System.nanoTime() < deadline) {
                        LanSession.TransactionResult result = client.drainTransactions().get(capture);
                        if (result != null) { captured = result.accepted; break; }
                        Thread.sleep(10);
                    }
                    if (!captured) throw new AssertionError("Capture mutation rejected");
                    Files.write(Paths.get("captured-key.txt"), entry.getKey().getBytes(java.nio.charset.StandardCharsets.UTF_8));
                    break;
                }
                placePlayer(client, world.mapId, -1, 16, 16, "left");
                Network.PokemonData data = new Network.PokemonData();
                data.name = "rattata";
                data.nickname = "PLACED";
                data.position = new com.badlogic.gdx.math.Vector2(16, 16);
                data.gender = "male";
                data.generation = Pokemon.Generation.CRYSTAL;
                data.level = 5;
                data.hp = 18;
                data.lanOwnerId = PROFILE_ID;
                LanCoop.CreatureInfo placed = new LanCoop.CreatureInfo();
                placed.layer = -1;
                placed.data = data;
                placed.direction = "down";
                String placement = UUID.randomUUID().toString();
                if (!client.transact(placement, Collections.singletonMap(PLACED, 0L), Collections.singletonMap(PLACED, Json.gson.toJson(placed))))
                    throw new AssertionError("Cannot enqueue placement");
                long placedBy = System.nanoTime() + 5_000_000_000L;
                LanSession.TransactionResult result = null;
                while (System.nanoTime() < placedBy && (result = client.takeTransactionResult(placement)) == null) Thread.sleep(10);
                if (result == null || !result.accepted) throw new AssertionError("Placement not accepted");
            }
        }
        ServerList list = new ServerList();
        list.entries.add(new ServerList.Entry("Local test", "127.0.0.1:" + args[0])); list.save();
        ServerList restored = new ServerList(); restored.load();
        if (!restored.entries.get(0).name.equals("Local test")) throw new AssertionError("Bookmark lost");
        System.out.println("PASS");
    }

    static void placePlayer(LanSession client, String map, int layer, float x, float y, String direction) throws Exception {
        LanSession.Pose before = client.peers().get(client.id());
        client.pose(new LanSession.Pose(client.id(), before.name, "gold", direction, map, layer, x, y, false));
        long deadline = System.nanoTime() + 5_000_000_000L;
        while (System.nanoTime() < deadline) {
            LanSession.Pose echo = client.peers().get(client.id());
            if (echo != null && echo != before && echo.x == x && echo.y == y && echo.layer == layer
                    && map.equals(echo.mapId) && direction.equals(echo.direction)) return;
            Thread.sleep(10);
        }
        throw new AssertionError("Timed out waiting for authoritative pose");
    }
}
