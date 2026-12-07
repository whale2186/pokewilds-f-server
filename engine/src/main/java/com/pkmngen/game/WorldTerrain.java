package com.pkmngen.game;

import com.badlogic.gdx.math.Vector2;
import java.util.Map;

/** Shared terrain normalization for saved maps, generated islands, and streamed replicas. */
final class WorldTerrain {
    private WorldTerrain() {}

    static void normalizeOverworld(Network.TileDataBase tile) {
        switch (tile.tileNameUpper) {
            case "house5_middle1_right1": tile.tileNameUpper = "house5_right1"; break;
            case "house5_middle1_left1": tile.tileNameUpper = "house5_left1"; break;
            case "house5_middle1_middle1": tile.tileNameUpper = "house5_middle1"; break;
            default: break;
        }
        switch (tile.tileName) {
            case "ledge1_corner_bl": tile.tileName = "green1"; tile.tileNameUpper = "ledges3_NE"; break;
            case "ledge1_corner_br": tile.tileName = "green1"; tile.tileNameUpper = "ledges3_NW"; break;
            case "bridge1_water2_lower": tile.tileName = "water2"; break;
            case "bridge1_water5_lower": tile.tileName = "water5"; break;
            case "bridge1_water2": case "bridge1_water5":
                if (tile instanceof Network.TileData) {
                    Network.TileData data = (Network.TileData) tile;
                    data.squishedTiles = tile.tileName.substring("bridge1_".length()) + "&"
                        + (data.squishedTiles == null ? "" : data.squishedTiles);
                    tile.tileName = "bridge1";
                }
                break;
            default: break;
        }
    }

    static void finishOverworld(PkmnMap map) {
        Map<Vector2, Tile> tiles = map.overworldTiles;
        // Normalize every tile before looking at its neighbors; HashMap order shouldn't affect the shoreline.
        for (Tile tile : tiles.values()) {
            Network.TileData data = null;
            if (tile.name.startsWith("bridge1_water") || tile.name.startsWith("ledge1_corner_")
                    || tile.nameUpper.startsWith("house5_middle1_")) {
                data = new Network.TileData();
                data.tileName = tile.name;
                data.tileNameUpper = tile.nameUpper;
                data.squishedTiles = tile.squishedTiles;
                normalizeOverworld(data);
            }
            if (data != null && (!tile.name.equals(data.tileName) || !tile.nameUpper.equals(data.tileNameUpper))) {
                tile.squishedTiles = data.squishedTiles;
                tile.init(data.tileName, data.tileNameUpper, tile.position, true, tile.routeBelongsTo);
            }
        }
        for (Tile tile : tiles.values()) map.coastify(tile, tiles, true);
        Vector2 above = new Vector2();
        for (Tile tile : tiles.values()) refreshBridge(tile, tiles, above);
        map.refreshCache = true;
    }

    static void refreshOverworldAt(PkmnMap map, Vector2 changed) {
        Map<Vector2, Tile> tiles = map.overworldTiles;
        Vector2 pos = new Vector2(), above = new Vector2();
        for (int dx = -16; dx <= 16; dx += 16) {
            for (int dy = -16; dy <= 16; dy += 16) {
                Tile tile = tiles.get(pos.set(changed).add(dx, dy));
                if (tile != null) {
                    map.coastify(tile, tiles, true);
                    refreshBridge(tile, tiles, above);
                }
            }
        }
    }

    private static void refreshBridge(Tile tile, Map<Vector2, Tile> tiles, Vector2 above) {
        Tile bridge = tiles.get(above.set(tile.position).add(0, 16));
        boolean underBridge = bridge != null && bridge.name.contains("bridge")
                && (tile.name.contains("water") || tile.name.contains("_tidal") || tile.name.contains("lava"));
        if (!underBridge && tile.belowBridge) {
            tile.belowBridge = false;
            tile.init();
        }
        if (underBridge) {
            tile.belowBridge = true;
            tile.isSolid = true;
        }
    }
}
