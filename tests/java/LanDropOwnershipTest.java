package com.pkmngen.game;

import com.badlogic.gdx.math.Vector2;
import java.lang.reflect.Field;

/** A party member placed in the world must not become an unowned wild spawn. */
public final class LanDropOwnershipTest {
    public static void main(String[] args) throws Exception {
        com.badlogic.gdx.utils.GdxNativesLoader.load();
        com.badlogic.gdx.Gdx.files = new com.badlogic.gdx.backends.lwjgl3.Lwjgl3Files();
        com.badlogic.gdx.Gdx.gl = com.badlogic.gdx.Gdx.gl20 = (com.badlogic.gdx.graphics.GL20) java.lang.reflect.Proxy.newProxyInstance(
                LanDropOwnershipTest.class.getClassLoader(), new Class<?>[]{com.badlogic.gdx.graphics.GL20.class},
                (proxy, method, arguments) -> "glGenTexture".equals(method.getName()) ? 1 : null);
        com.badlogic.gdx.Gdx.graphics = (com.badlogic.gdx.Graphics) java.lang.reflect.Proxy.newProxyInstance(
                LanDropOwnershipTest.class.getClassLoader(), new Class<?>[]{com.badlogic.gdx.Graphics.class},
                (proxy, method, arguments) -> {
                    if ("getGL20".equals(method.getName())) return com.badlogic.gdx.Gdx.gl20;
                    if (method.getReturnType() == boolean.class) return false;
                    return null;
                });
        com.badlogic.gdx.Gdx.app = (com.badlogic.gdx.Application) java.lang.reflect.Proxy.newProxyInstance(
                LanDropOwnershipTest.class.getClassLoader(), new Class<?>[]{com.badlogic.gdx.Application.class},
                (proxy, method, arguments) -> {
                    switch (method.getName()) {
                        case "getType": return com.badlogic.gdx.Application.ApplicationType.HeadlessDesktop;
                        case "hashCode": return System.identityHashCode(proxy);
                        case "equals": return proxy == arguments[0];
                        default: return null;
                    }
                });
        Game game = new Game();
        Game.staticGame = game;
        game.gameThread = Thread.currentThread();
        game.map = new PkmnMap("fixture");
        game.player = new Player();
        game.coop = new LanCoop(game, LanOptions.parse(new String[]{"--coop-host=127.0.0.1:54555", "--coop-name=Trainer", "--coop-new=fixture"}));
        Field identity = LanCoop.class.getDeclaredField("playerIdentity");
        identity.setAccessible(true);
        String id = "eb7becb5-1968-43d4-a7c6-166129de12cd";
        identity.set(game.coop, id);
        try {
            Pokemon keeper = new Pokemon("pikachu", 5, Pokemon.Generation.CRYSTAL, false);
            Pokemon dropped = new Pokemon("rattata", 5, Pokemon.Generation.CRYSTAL, false);
            game.player.pokemon.clear();
            game.player.pokemon.add(keeper);
            game.player.pokemon.add(dropped);
            dropped.position = new Vector2(16, 16);
            dropped.isRunning = dropped.aggroPlayer = true;
            dropped.new RemoveFromInventory().firstStep(game);
            Network.PokemonData data = new Network.PokemonData(dropped);
            if (!id.equals(data.lanOwnerId) || dropped.previousOwner != game.player)
                throw new AssertionError("Dropping an untagged party member publishes an unowned wild Pokémon");
            if (dropped.isRunning || dropped.aggroPlayer || !game.map.pokemon.containsValue(dropped) || game.player.pokemon.contains(dropped))
                throw new AssertionError("Dropped creature retained wild state or was not transferred to the world");
            System.out.println("PASS dropped Pokémon retain stable ownership");
            verifyReplicatedSwimming(game, dropped);
            verifyTidalTile(game);
        } finally {
            game.coop = null;
        }
    }

    @SuppressWarnings("unchecked")
    private static void verifyReplicatedSwimming(Game game, Pokemon sample) throws Exception {
        Vector2 land = new Vector2(0, 0), water = new Vector2(16, 0);
        game.map.pokemon.clear();
        game.map.overworldTiles.put(land, new Tile("green1", "", land, false));
        game.map.overworldTiles.put(water, new Tile("water1", "", water, false));
        Network.PokemonData data = new Network.PokemonData(sample);
        data.position = land;
        data.isInterior = false;
        data.interiorIndex = 100;
        LanCoop.CreatureInfo state = new LanCoop.CreatureInfo();
        state.data = data;
        state.layer = -1;
        game.coop = new LanCoop(game, LanOptions.parse(new String[]{"--coop-join=127.0.0.1:54555", "--coop-name=Observer"}));
        Field identity = LanCoop.class.getDeclaredField("playerIdentity");
        identity.setAccessible(true);
        identity.set(game.coop, "observer");
        java.lang.reflect.Method apply = LanCoop.class.getDeclaredMethod("apply", String.class, String.class);
        apply.setAccessible(true);
        Field baseline = LanCoop.class.getDeclaredField("baseline");
        baseline.setAccessible(true);
        java.util.Map<String,String> current = (java.util.Map<String,String>)baseline.get(game.coop);
        String key = "pokemon:test";
        String landState = com.pkmngen.game.util.Json.gson.toJson(state);
        apply.invoke(game.coop, key, landState);
        Pokemon replica = game.map.pokemon.get(land);
        if (replica == null || replica.inWater) throw new AssertionError("Land replica incorrectly initialized");
        current.put(key, landState);
        data.position = water;
        String waterState = com.pkmngen.game.util.Json.gson.toJson(state);
        apply.invoke(game.coop, key, waterState);
        if (game.map.pokemon.get(water) != replica || !replica.inWater)
            throw new AssertionError("Streamed creature moved into water without switching to the swimming render state");
        current.put(key, waterState);
        apply.invoke(game.coop, key, landState);
        if (game.map.pokemon.get(land) != replica || replica.inWater)
            throw new AssertionError("Streamed creature left water without restoring the land render state");
        System.out.println("PASS replicated creatures switch water rendering at terrain boundaries");
    }

    private static void verifyTidalTile(Game game) throws Exception {
        if (TideCycle.lowAt("day", 18000) || !TideCycle.lowAt("day", 13000)
                || TideCycle.lowAt("day", 5000) || !TideCycle.lowAt("night", 5000))
            throw new AssertionError("Tide phases differ from the original day/night cycle");
        Vector2 bank = new Vector2(0, 32), shore = new Vector2(16, 32);
        Tile bankTile = new Tile("sand3", "", bank, false);
        game.map.overworldTiles.put(bank, bankTile);
        java.lang.reflect.Method apply = LanCoop.class.getDeclaredMethod("apply", String.class, String.class);
        apply.setAccessible(true);
        Field initialized = LanCoop.class.getDeclaredField("initialized");
        initialized.setAccessible(true);
        initialized.set(game.coop, true);
        Network.TileData data = new Network.TileData();
        data.pos = shore;
        data.interiorIndex = -1;
        data.tileNameUpper = "";
        Vector2 lava = new Vector2(32, 32);
        Tile lavaTile = new Tile("lava1_NE", "", lava, true);
        game.map.overworldTiles.put(lava, lavaTile);
        for (boolean low : new boolean[]{false, true, false}) {
            data.tileName = TideCycle.tileName("sand3_tidalwater", low);
            Tile solo = Tile.get(data, null);
            apply.invoke(game.coop, "tile:-1:16:32", com.pkmngen.game.util.Json.gson.toJson(data));
            Tile replica = game.map.overworldTiles.get(shore);
            if (replica.isTidal == low || replica.isGrass == low || replica.isTidal != solo.isTidal
                    || replica.isGrass != solo.isGrass || replica.isWater != solo.isWater)
                throw new AssertionError("Multiplayer tidal flags differ from solo at " + data.tileName);
            if ((bankTile.shoreTidal == null) != low) throw new AssertionError("Shoreline did not update on adjacent land");
            if (!lavaTile.name.equals("lava1_NE")) throw new AssertionError("Replica rerolled an unrelated lava tile next to a tide update: " + lavaTile.name);
        }
        System.out.println("PASS tidal replicas and nearby shoreline use solo terrain state");
    }
}
