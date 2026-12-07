package com.pkmngen.game;

import com.badlogic.gdx.math.Vector2;
import com.pkmngen.game.multiplayer.LanSession;
import com.pkmngen.game.util.Json;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Random;
import java.util.UUID;

/** Headless simulation must publish a real, reconstructible egg without owner clients online. */
public final class DedicatedBreedingTest {
    public static void main(String[] args) throws Exception {
        LanCoop.WorldInfo world = new LanCoop.WorldInfo();
        world.mapId = "0,0";
        world.dedicated = true;
        Map<String, String> resources = new LinkedHashMap<>();
        for (int x = -48; x <= 64; x += 16) for (int y = -48; y <= 48; y += 16) {
            Network.TileData tile = new Network.TileData();
            tile.pos = new Vector2(x, y);
            tile.tileName = "green1";
            tile.tileNameUpper = "";
            tile.interiorIndex = -1;
            resources.put("tile:-1:" + x + ":" + y, Json.gson.toJson(tile));
        }
        String owner = "eb7becb5-1968-43d4-a7c6-166129de12cd";
        parent(resources, "raticate", "female", 0, owner);
        parent(resources, "rattata", "male", 16, owner);
        try (LanSession host = LanSession.host("127.0.0.1", 0, "server", "{}", resources, (id, pose, key, before, after) -> true);
             LanSession observer = LanSession.join("127.0.0.1", host.port(), "observer")) {
            DedicatedSimulation simulation = new DedicatedSimulation(world, new Random(4));
            simulation.tick(host, 7200, false);
            long deadline = System.nanoTime() + 2_000_000_000L;
            Map.Entry<String, LanSession.Value> laid = null;
            do {
                for (Map.Entry<String,LanSession.Value> entry : observer.resources().entrySet()) {
                    if (entry.getKey().startsWith("pokemon:") && entry.getValue().json != null
                            && "egg".equals(Json.gson.fromJson(entry.getValue().json, LanCoop.CreatureInfo.class).data.name)) {
                        laid = entry;
                        break;
                    }
                }
                if (laid == null) Thread.sleep(10);
            } while (laid == null && System.nanoTime() < deadline);
            if (!DedicatedSpecies.get("magikarp").eggGroups.contains("EGG_WATER_2"))
                throw new AssertionError("Numbered water egg group was not loaded");
            if (laid == null) throw new AssertionError("Dedicated server never published an egg for a compatible offline pair");
            LanCoop.CreatureInfo egg = Json.gson.fromJson(laid.getValue().json, LanCoop.CreatureInfo.class);
            if (!"rattata".equals(egg.data.eggHatchInto) || !owner.equals(egg.data.lanOwnerId)
                    || egg.data.friendliness != 15 || egg.data.hp != 18
                    || egg.layer != -1 || egg.data.position.equals(new Vector2(0, 0)) || egg.data.position.equals(new Vector2(16, 0)))
                throw new AssertionError("Egg has wrong species, owner, layer or position: " + laid.getValue().json);
            try (LanSession late = LanSession.join("127.0.0.1", host.port(), "late")) {
                if (!laid.getValue().json.equals(late.resources().get(laid.getKey()).json))
                    throw new AssertionError("Egg missing from late join snapshot");
            }
            System.out.println("PASS dedicated breeding is published with the correct species and owner");
        }
    }

    private static void parent(Map<String, String> resources, String name, String gender, int x, String owner) {
        Network.PokemonData data = new Network.PokemonData();
        data.name = name;
        data.position = new Vector2(x, 0);
        data.gender = gender;
        data.level = 20;
        data.hp = 30;
        data.generation = Pokemon.Generation.CRYSTAL;
        data.lanOwnerId = owner;
        data.lanOwnerName = data.previousOwnerName = "Trainer";
        LanCoop.CreatureInfo info = new LanCoop.CreatureInfo();
        info.layer = -1;
        info.data = data;
        resources.put("pokemon:" + UUID.randomUUID(), Json.gson.toJson(info));
    }
}
