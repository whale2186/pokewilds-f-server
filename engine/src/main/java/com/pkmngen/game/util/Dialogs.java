package com.pkmngen.game.util;

import com.badlogic.gdx.Gdx;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.lang.reflect.Method;

public final class Dialogs {
   private Dialogs() {}

   public static void showMessage(String title, String message) {
      if (trySwingMessage(title, message)) {
         return;
      }
      Gdx.app.error("PokeWilds", (title != null && !title.isEmpty() ? title + ": " : "") + message);
   }

   public static boolean showConfirm(String title, String message) {
      Boolean result = trySwingConfirm(title, message);
      if (result != null) {
         return result;
      }
      Gdx.app.log("PokeWilds", "Confirmation requested (defaulting yes): " + message);
      return true;
   }

   public static void showError(String title, String message, Throwable throwable) {
      StringWriter sw = new StringWriter();
      if (throwable != null) {
         throwable.printStackTrace(new PrintWriter(sw));
      }
      String full = message + (throwable != null ? "\n\n" + sw.toString() : "");
      showMessage(title, full);
   }

   private static boolean trySwingMessage(String title, String message) {
      try {
         Class<?> jop = Class.forName("javax.swing.JOptionPane");
         Method show = jop.getMethod("showMessageDialog", java.awt.Component.class, Object.class, String.class, int.class);
         show.invoke(null, null, message, title, 1);
         return true;
      } catch (Throwable ignored) {
         return false;
      }
   }

   private static Boolean trySwingConfirm(String title, String message) {
      try {
         Class<?> jop = Class.forName("javax.swing.JOptionPane");
         Method confirm = jop.getMethod("showConfirmDialog", java.awt.Component.class, Object.class, String.class, int.class);
         Object res = confirm.invoke(null, null, message, title, 0);
         if (res instanceof Integer) {
            return (Integer) res == 0;
         }
      } catch (Throwable ignored) {
      }
      return null;
   }
}
