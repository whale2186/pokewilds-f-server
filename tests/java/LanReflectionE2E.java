package com.pkmngen.game;

import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.backends.lwjgl3.Lwjgl3Application;
import com.badlogic.gdx.backends.lwjgl3.Lwjgl3ApplicationConfiguration;
import com.badlogic.gdx.graphics.Color;
import com.badlogic.gdx.graphics.Pixmap;
import com.badlogic.gdx.graphics.PixmapIO;
import com.badlogic.gdx.graphics.g2d.Sprite;
import com.badlogic.gdx.math.Vector2;
import com.badlogic.gdx.math.Vector3;
import com.badlogic.gdx.utils.ScreenUtils;
import com.pkmngen.game.multiplayer.LanSession;
import com.pkmngen.game.util.Json;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/** Real guest snapshot + pose over loopback; compare framebuffer pixels with the solo pass. */
public final class LanReflectionE2E extends Game {
    private static final int WIDTH = 320, HEIGHT = 288, X = 16, Y = 0;
    private static final String PUDDLE = "sand1_puddle1[N][S][E][W]";
    private static final Color DIM = new Color(.4f, .4f, .7f, 1);
    private final long deadline = System.nanoTime() + 20_000_000_000L;
    private final LanSession host;
    private boolean flying;
    private boolean finished;

    private LanReflectionE2E(LanSession host) {
        super(new String[]{"--coop-join=127.0.0.1:" + host.port(), "--coop-name=guest"}, 2);
        this.host = host;
    }

    public static void main(String[] args) throws Exception {
        LanCoop.WorldInfo world = new LanCoop.WorldInfo();
        world.worldId = "reflection";
        world.worldUid = UUID.randomUUID().toString();
        world.mapId = "0,0";
        world.spawn = new Vector2(-32, 0);
        world.timeOfDay = "day";
        world.bottomLeft = new Vector2(-160, -160);
        world.topRight = new Vector2(160, 160);
        world.edges = new ArrayList<>(Collections.singletonList(world.bottomLeft));
        Map<String, String> tiles = new LinkedHashMap<>();
        for (int y = -32; y <= 16; y += 16) {
            for (int x = -48; x <= 48; x += 16) {
                Network.TileData tile = new Network.TileData();
                tile.pos = new Vector2(x, y);
                tile.tileName = y <= 0 && x >= 0 ? PUDDLE : "sand1";
                tile.tileNameUpper = "";
                tiles.put("tile:-1:" + x + ":" + y, Json.gson.toJson(tile));
            }
        }
        try (LanSession host = LanSession.host("127.0.0.1", 0, "shore", Json.gson.toJson(world), tiles, null)) {
            host.pose(new LanSession.Pose(host.id(), "shore", "gold", "down", world.mapId, -1, X, Y, false));
            Lwjgl3ApplicationConfiguration config = new Lwjgl3ApplicationConfiguration();
            config.setInitialVisible(false);
            config.setWindowedMode(WIDTH, HEIGHT);
            config.setForegroundFPS(60);
            config.setIdleFPS(60);
            config.disableAudio(true);
            new Lwjgl3Application(new LanReflectionE2E(host), config);
        }
    }

    @Override public void create() {
        super.create();
        InputProcessor.acceptInput = false;
        musicDisabled = true;
    }

    @Override public void render() {
        if (finished) return;
        super.render();
        if (coop.problem() != null) throw new AssertionError(coop.problem());
        if (System.nanoTime() > deadline) throw new AssertionError("Timed out waiting for peer pose, flying=" + flying);
        Player peer = players.get(host.id());
        if (!coop.ready() || peer == null || peer.currSprite == null || peer.network.tiles != map.tiles
                || !coop.renderPosition(peer).epsilonEquals(X, Y, .01f) || peer.currSprite.isFlipX() != flying) return;
        verify(peer, flying ? "flying" : "standing");
        if (!flying) {
            // A separate frame flag proves the joined renderer decoded this visual rather than the old pose.
            flying = true;
            host.pose(new LanSession.Pose(host.id(), "shore", "gold", "down", "0,0", -1, X, Y, false, false,
                    Color.rgba8888(peer.color), Color.rgba8888(peer.skinColor),
                    "{\"texture\":0,\"x\":0,\"y\":0,\"width\":16,\"height\":16,\"flipX\":true,\"flying\":true}"));
            return;
        }
        verifyOpaqueTerrain("sand1");
        verifyOpaqueTerrain("water2");
        System.out.println("PASS LAN avatar reflections match solo framebuffer pixels in every ripple phase");
        finished = true;
        Gdx.app.exit();
    }

    private void verify(Player peer, String pose) {
        DrawMap terrain = actionStack.stream().filter(DrawMap.class::isInstance)
                .map(DrawMap.class::cast).findFirst().orElseThrow(() -> new AssertionError("Missing map action"));
        DrawReflections reflections = actionStack.stream().filter(DrawReflections.class::isInstance)
                .map(DrawReflections.class::cast).findFirst().orElseThrow(() -> new AssertionError("Missing reflection action"));
        LanCoop multiplayer = coop;
        Sprite localSprite = player.currSprite;
        Vector2 localPosition = player.position.cpy();
        cam.position.set(0, 0, 0);
        cam.update();
        map.setView(this, cam);
        try {
            for (int phase : new int[]{0, 12, 24, 36}) {
                // Sample a tinted phase as well as the normal daytime batch.
                Color tint = phase == 12 ? DIM : Color.WHITE;
                Pixmap off = frame(terrain, null, phase, tint);
                Pixmap remote = frame(terrain, reflections, phase, tint);
                coop = null;
                players.clear();
                player.position.set(peer.position);
                player.currSprite = peer.currSprite;
                Pixmap solo = frame(terrain, reflections, phase, tint);
                players.put(host.id(), peer);
                player.currSprite = localSprite;
                player.position.set(localPosition);
                coop = multiplayer;
                try {
                    if (phase == 0) {
                        write(pose + "-no-reflection.png", off);
                        write(pose + "-solo.png", solo);
                        write(pose + "-multiplayer.png", remote);
                    }
                    int visible = 0, matches = 0, unexpected = 0;
                    for (int y = Y - 12; y < Y + 4; y++) {
                        for (int x = X; x < X + 18; x++) {
                            Vector3 pixel = cam.project(new Vector3(x + .5f, y + .5f, 0), 0, 0, WIDTH, HEIGHT);
                            int b = off.getPixel((int) pixel.x, (int) pixel.y);
                            int s = solo.getPixel((int) pixel.x, (int) pixel.y);
                            int r = remote.getPixel((int) pixel.x, (int) pixel.y);
                            if (s != b) { visible++; if (r == s) matches++; }
                            else if (r != b) unexpected++;
                        }
                    }
                    System.out.printf("pose=%s phase=%d dim=%s solo reflection pixels=%d exact peer matches=%d extra peer pixels=%d%n",
                            pose, phase, tint == DIM, visible, matches, unexpected);
                    if (visible < 12 || matches != visible || unexpected != 0) {
                        throw new AssertionError(pose + " peer reflection must match the solo avatar at phase " + phase);
                    }
                } finally {
                    solo.dispose(); remote.dispose(); off.dispose();
                }
            }
        } finally {
            coop = multiplayer;
            players.put(host.id(), peer);
            player.currSprite = localSprite;
            player.position.set(localPosition);
        }
    }

    private void verifyOpaqueTerrain(String tileName) {
        DrawMap terrain = actionStack.stream().filter(DrawMap.class::isInstance)
                .map(DrawMap.class::cast).findFirst().get();
        DrawReflections reflections = actionStack.stream().filter(DrawReflections.class::isInstance)
                .map(DrawReflections.class::cast).findFirst().get();
        Map<Vector2, Tile> original = new LinkedHashMap<>();
        for (int x = X; x <= X + 16; x += 16) {
            for (int y = Y - 16; y <= Y; y += 16) {
                Vector2 at = new Vector2(x, y);
                original.put(at, map.tiles.put(at, new Tile(tileName, at)));
            }
        }
        map.refreshCache = true;
        map.setView(this, cam);
        Pixmap off = frame(terrain, null, 0, Color.WHITE);
        Pixmap on = frame(terrain, reflections, 0, Color.WHITE);
        try {
            for (int y = Y - 12; y < Y + 4; y++) {
                for (int x = X; x < X + 16; x++) {
                    Vector3 pixel = cam.project(new Vector3(x + .5f, y + .5f, 0), 0, 0, WIDTH, HEIGHT);
                    if (off.getPixel((int) pixel.x, (int) pixel.y) != on.getPixel((int) pixel.x, (int) pixel.y)) {
                        throw new AssertionError("Reflection leaked over opaque " + tileName);
                    }
                }
            }
            System.out.println("PASS reflection is masked by " + tileName);
        } finally {
            off.dispose(); on.dispose();
            map.tiles.putAll(original);
            map.refreshCache = true;
        }
    }

    private Pixmap frame(DrawMap terrain, DrawReflections reflections, int phase, Color tint) {
        ScreenUtils.clear(Color.WHITE);
        rippleTimer = phase;
        mapBatch.setProjectionMatrix(cam.combined);
        mapBatch.setColor(tint);
        mapBatch.begin();
        if (reflections != null) reflections.step(this);
        if (!mapBatch.getColor().equals(tint)) throw new AssertionError("Reflection pass did not restore batch tint");
        terrain.step(this);
        mapBatch.end();
        return Pixmap.createFromFrameBuffer(0, 0, WIDTH, HEIGHT);
    }

    private static void write(String name, Pixmap frame) {
        PixmapIO.writePNG(Gdx.files.local(name), frame, -1, true);
    }
}
