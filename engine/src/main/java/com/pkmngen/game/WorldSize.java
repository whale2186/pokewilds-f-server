package com.pkmngen.game;

import java.util.Locale;

/** The island generator's size presets, shared by the solo menu and dedicated server. */
enum WorldSize {
    S(30000), M(40000), L(50000), XL(54000), XXL(56000);

    final int radius;

    WorldSize(int radius) { this.radius = radius; }

    static WorldSize parseDedicated(String value) {
        switch (value.toUpperCase(Locale.ROOT)) {
            case "S": return S;
            case "M": return M;
            default: throw new IllegalArgumentException("Dedicated world size must be S or M; larger islands can exceed the multiplayer snapshot limit");
        }
    }

    static int fromMenu(int index) {
        return index < 0 ? 10000 : values()[Math.max(0, index - 1)].radius;
    }
}
