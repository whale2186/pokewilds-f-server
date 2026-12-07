package com.pkmngen.game;

import com.badlogic.gdx.math.Vector2;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;
import java.util.Set;

/** World-only breeding on the headless host; no rendering or connected owner is required. */
final class DedicatedBreeding {
    static final int EGG_INTERVAL = 7200;
    private static final int[][] ADJACENT = {{0, -16}, {0, 16}, {-16, 0}, {16, 0}};
    private final Map<String, List<LanCoop.CreatureInfo>> byTile;
    private final Map<String, LanCoop.CreatureInfo> newEggs = new HashMap<>();

    DedicatedBreeding(Map<String, List<LanCoop.CreatureInfo>> byTile) { this.byTile = byTile; }

    LanCoop.CreatureInfo tick(LanCoop.CreatureInfo parent, DedicatedSpecies species, int frames,
                              Map<String, com.pkmngen.game.multiplayer.LanSession.Value> world,
                              Set<String> occupied, Set<String> players, Random random) {
        boolean ditto = species.eggGroups.contains("EGG_DITTO");
        if (species.eggGroups.isEmpty() || (!ditto && !"female".equals(parent.data.gender))) return null;
        LanCoop.CreatureInfo mate = null;
        int eggs = 0;
        float x = parent.data.position.x, y = parent.data.position.y;
        int centerX = (int)Math.floor(x / 16) * 16, centerY = (int)Math.floor(y / 16) * 16;
        for (int dx = -48; dx <= 48; dx += 16) for (int dy = -48; dy <= 48; dy += 16) {
            String key = DedicatedSimulation.tileKey(parent.layer, centerX + dx, centerY + dy);
            if (newEggs.containsKey(key)) eggs++;
            List<LanCoop.CreatureInfo> neighbors = byTile.get(key);
            if (neighbors == null) continue;
            for (LanCoop.CreatureInfo neighbor : neighbors) {
                if ("egg".equals(neighbor.data.name)) eggs++;
                else if (mate == null && neighbor.data != parent.data && neighbor.data.hp > 0
                        && neighbor.encounterOwner == null && !neighbor.data.aggroPlayer
                        && compatible(parent, species, ditto, neighbor)) mate = neighbor;
            }
        }
        if (mate == null || eggs >= 3) return null;
        int remaining = parent.breedingFramesRemaining == null ? EGG_INTERVAL : parent.breedingFramesRemaining;
        parent.breedingFramesRemaining = Math.max(0, remaining - frames);
        if (parent.breedingFramesRemaining > 0 || x % 16 != 0 || y % 16 != 0) return null;
        for (int[] offset : ADJACENT) {
            Vector2 pos = new Vector2(x + offset[0], y + offset[1]);
            String key = DedicatedSimulation.tileKey(parent.layer, pos.x, pos.y);
            if (!occupied.contains(key) && !players.contains(key)
                    && DedicatedSimulation.walkable(DedicatedSimulation.tile(world, key))) {
                String base = DedicatedSpecies.baseForm(ditto ? mate.data.name : parent.data.name);
                if ("nidoran_f".equals(base) && random.nextBoolean()) base = "nidoran_m";
                DedicatedSpecies offspring;
                try { offspring = DedicatedSpecies.get(base); }
                catch (IllegalArgumentException | IllegalStateException unknown) { return null; }
                LanCoop.CreatureInfo egg = new LanCoop.CreatureInfo();
                egg.layer = parent.layer;
                egg.direction = "down";
                Network.PokemonData data = egg.data = new Network.PokemonData();
                data.name = data.nickname = "egg";
                data.eggHatchInto = base;
                data.attacks = offspring.eggAttacks(base, mate.data.attacks);
                data.level = 5;
                data.exp = offspring.experience(5);
                data.hp = (offspring.hp + 50) * data.level / 50 + 10;
                data.generation = Pokemon.Generation.CRYSTAL;
                data.gender = offspring.gender(random);
                data.friendliness = offspring.eggCycles;
                data.isShiny = random.nextInt(256) == 0;
                data.position = pos;
                data.isInterior = egg.layer != -1;
                data.interiorIndex = data.isInterior ? egg.layer : 100;
                data.lanOwnerId = parent.data.lanOwnerId;
                data.lanOwnerName = parent.data.lanOwnerName;
                data.previousOwnerName = parent.data.previousOwnerName;
                parent.breedingFramesRemaining = EGG_INTERVAL;
                newEggs.put(key, egg);
                occupied.add(key);
                return egg;
            }
        }
        return null;
    }

    private static boolean compatible(LanCoop.CreatureInfo parent, DedicatedSpecies species, boolean ditto,
                                      LanCoop.CreatureInfo mate) {
        // A second creature in the same overlapping position cannot be the same parent.
        if (parent.data.position.equals(mate.data.position) && parent.data.name.equals(mate.data.name)
                && java.util.Objects.equals(parent.data.gender, mate.data.gender)) return false;
        DedicatedSpecies other;
        try { other = DedicatedSpecies.get(mate.data.name.toLowerCase(Locale.ROOT)); }
        catch (IllegalArgumentException | IllegalStateException unknown) { return false; }
        if (other.eggGroups.isEmpty()) return false;
        if (ditto) return !other.eggGroups.contains("EGG_DITTO") && !"female".equals(mate.data.gender);
        if (other.eggGroups.contains("EGG_DITTO")) return true;
        if (!"male".equals(mate.data.gender)) return false;
        for (String group : species.eggGroups) if (other.eggGroups.contains(group)) return true;
        return false;
    }
}
