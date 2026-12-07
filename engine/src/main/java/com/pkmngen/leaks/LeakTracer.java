package com.pkmngen.leaks;

public interface LeakTracer {
   void expectWeaklyReachable(Object obj, String description);

   public static final class NoOp implements LeakTracer {
      public static final NoOp INSTANCE = new NoOp();

      private NoOp() {}

      @Override
      public void expectWeaklyReachable(Object obj, String description) {}
   }
}
