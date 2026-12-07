package com.pkmngen.game;

/** Stable shoreline states shared by the rendered and headless day/night loops. */
final class TideCycle {
    static final int MIDDAY_LOW = 13000, EVENING_HIGH = 5000, DAWN_HIGH = 18000;
    private TideCycle() {}

    static boolean transitionFrame(int remaining) {
        return remaining == EVENING_HIGH || remaining == MIDDAY_LOW || remaining == DAWN_HIGH;
    }

    static boolean lowAt(String timeOfDay, int remaining) {
        // 5000 is reached twice: the late-day countdown raises the tide, then
        // the switch to night resets it to 5000 and lowers the tide again.
        return "night".equals(timeOfDay) || ("day".equals(timeOfDay) && remaining <= MIDDAY_LOW && remaining > EVENING_HIGH);
    }

    static String tileName(String name, boolean low) {
        return low ? name.replace("_tidalwater", "_tidaloff") : name.replace("_tidaloff", "_tidalwater");
    }
}
