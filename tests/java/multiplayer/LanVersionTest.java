package multiplayer;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.pkmngen.game.multiplayer.LanSession;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.concurrent.atomic.AtomicReference;

public final class LanVersionTest {
    public static void main(String[] args) throws Exception {
        try (LanSession host = LanSession.host("127.0.0.1", 0, "host", "{}", Collections.emptyMap(), null);
             Socket legacy = new Socket("127.0.0.1", host.port())) {
            legacy.setSoTimeout(3000);
            send(legacy, "{\"type\":\"HELLO\",\"version\":1,\"name\":\"legacy\"}");
            JsonObject refusal = read(legacy);
            if (!"VERSION_MISMATCH".equals(refusal.get("type").getAsString()) || refusal.get("version").getAsInt() != 2)
                throw new AssertionError("Host did not advertise its required protocol before sending world data: " + refusal);
            if (legacy.getInputStream().read() != -1 || host.peers().size() != 1)
                throw new AssertionError("Incompatible player admitted");
            try (LanSession matching = LanSession.join("127.0.0.1", host.port(), "matching")) {
                if (!matching.isConnected()) throw new AssertionError("Matching client rejected");
            }
        }
        try (ServerSocket listener = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) {
            AtomicReference<Throwable> error = new AtomicReference<>();
            Thread peer = new Thread(() -> {
                try (Socket socket = listener.accept()) {
                    read(socket);
                    send(socket, "{\"type\":\"VERSION_MISMATCH\",\"version\":3}");
                } catch (Throwable failure) { error.set(failure); }
            });
            peer.start();
            try (LanSession ignored = LanSession.join("127.0.0.1", listener.getLocalPort(), "testing")) {
                throw new AssertionError("Incompatible server admitted");
            } catch (IOException expected) {
                if (!expected.getMessage().contains("client protocol 2") || !expected.getMessage().contains("server requires 3"))
                    throw new AssertionError("Missing version mismatch explanation: " + expected.getMessage());
            } finally {
                peer.join(3000);
            }
            if (peer.isAlive() || error.get() != null) throw new AssertionError("Fixture did not finish", error.get());
        }
        System.out.println("PASS matching client/server and clean version refusals in both directions");
    }
    private static JsonObject read(Socket socket) throws IOException {
        DataInputStream in = new DataInputStream(socket.getInputStream());
        byte[] bytes = new byte[in.readInt()];
        in.readFully(bytes);
        return new JsonParser().parse(new String(bytes, StandardCharsets.UTF_8)).getAsJsonObject();
    }
    private static void send(Socket socket, String text) throws IOException {
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        DataOutputStream out = new DataOutputStream(socket.getOutputStream());
        out.writeInt(bytes.length);
        out.write(bytes);
        out.flush();
    }
}
