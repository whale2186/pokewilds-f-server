package com.pkmngen.game.util;

import com.badlogic.gdx.audio.Music;
import com.badlogic.gdx.audio.Music.OnCompletionListener;
import com.pkmngen.game.util.audio.AudioLoader;
import java.lang.reflect.Method;

public class LinkedMusic implements Music {
   Music music1;
   Music music2;
   Music currMusic;
   private static Object gbsPlayerInstance;
   private static boolean gbsFailed;
   public LinkedMusic.Type type = LinkedMusic.Type.NORMAL;

   public static Object getGbsPlayer() {
      if (gbsPlayerInstance == null && !gbsFailed) {
         try {
            Class<?> cls = Class.forName("gme.VGMPlayer");
            gbsPlayerInstance = cls.getConstructor(int.class).newInstance(44100);
         } catch (Throwable t) {
            gbsFailed = true;
            gbsPlayerInstance = null;
         }
      }
      return gbsPlayerInstance;
   }

   public LinkedMusic(String m1, String m2) {
      if (!m1.contains("pkmnmansion1") && !m2.contains("pkmnmansion1")) {
         this.music1 = AudioLoader.loadMusic(m1 + ".ogg");
         this.music1.setLooping(false);
         this.currMusic = this.music1;
         if (!m2.equals("")) {
            this.music1.setOnCompletionListener(new OnCompletionListener() {
               @Override
               public void onCompletion(Music music) {
                  LinkedMusic.this.music2.play();
                  LinkedMusic.this.currMusic = LinkedMusic.this.music2;
               }
            });
            this.music2 = AudioLoader.loadMusic(m2 + ".ogg");
            this.music2.setLooping(true);
            this.music2.play();
            this.music2.pause();
         }
      } else {
         this.type = LinkedMusic.Type.GME;
         try {
            Object player = getGbsPlayer();
            if (player != null) {
               Method load = player.getClass().getMethod("loadFile", String.class, String.class);
               load.invoke(player, "DMG-APEE-USA.gbs", "DMG-APEE-USA.gbs");
               Method start = player.getClass().getMethod("startTrack", int.class, int.class);
               start.invoke(player, 38, 100);
            }
         } catch (Exception e) {
            e.printStackTrace();
         }
      }
   }

   @Override
   public void play() {
      if (this.type == LinkedMusic.Type.GME) {
         try {
            Object player = getGbsPlayer();
            if (player != null) {
               Method isPlaying = player.getClass().getMethod("isPlaying");
               if (!((Boolean) isPlaying.invoke(player))) {
                  Method play = player.getClass().getMethod("play");
                  play.invoke(player);
               }
            }
         } catch (Exception e) {
            e.printStackTrace();
         }
      } else {
         this.currMusic.play();
      }
   }

   @Override
   public void pause() {
      if (this.type == LinkedMusic.Type.GME) {
         try {
            Object player = getGbsPlayer();
            if (player != null) {
               Method isPlaying = player.getClass().getMethod("isPlaying");
               if ((Boolean) isPlaying.invoke(player)) {
                  Method pause = player.getClass().getMethod("pause");
                  pause.invoke(player);
               }
            }
         } catch (Exception e) {
            e.printStackTrace();
         }
      } else {
         this.currMusic.pause();
      }
   }

   @Override
   public void stop() {
      if (this.type == LinkedMusic.Type.GME) {
         try {
            Object player = getGbsPlayer();
            if (player != null) {
               Method stop = player.getClass().getMethod("stop");
               stop.invoke(player);
            }
         } catch (Exception e) {
            e.printStackTrace();
         }
      } else {
         if (this.music2 != null) {
            this.music2.stop();
         }

         this.music1.stop();
         this.currMusic = this.music1;
      }
   }

   @Override
   public boolean isPlaying() {
      if (this.type == LinkedMusic.Type.GME) {
         try {
            Object player = getGbsPlayer();
            if (player != null) {
               Method isPlaying = player.getClass().getMethod("isPlaying");
               return (Boolean) isPlaying.invoke(player);
            }
         } catch (Exception ignored) {}
         return false;
      }
      return this.currMusic.isPlaying();
   }

   @Override
   public void setLooping(boolean isLooping) {
      if (this.type == LinkedMusic.Type.GME) {
         System.out.println("hi");
      } else {
         this.currMusic.setLooping(isLooping);
      }
   }

   @Override
   public boolean isLooping() {
      return this.type == LinkedMusic.Type.GME ? true : this.currMusic.isLooping();
   }

   @Override
   public void setVolume(float volume) {
      if (this.type == LinkedMusic.Type.GME) {
         try {
            Object player = getGbsPlayer();
            if (player != null) {
               Method setVol = player.getClass().getMethod("setVolume", double.class);
               setVol.invoke(player, (double) volume);
            }
         } catch (Exception e) {
            e.printStackTrace();
         }
      } else {
         if (this.music2 != null) {
            this.music2.setVolume(volume);
         }

         this.music1.setVolume(volume);
      }
   }

   @Override
   public float getVolume() {
      if (this.type == LinkedMusic.Type.GME) {
         try {
            Object player = getGbsPlayer();
            if (player != null) {
               Method getVol = player.getClass().getMethod("getVolume");
               return ((Double) getVol.invoke(player)).floatValue();
            }
         } catch (Exception ignored) {}
         return 0.0F;
      }
      return this.currMusic.getVolume();
   }

   @Override
   public void setPan(float pan, float volume) {
      if (this.type != LinkedMusic.Type.GME) {
         this.currMusic.setPan(pan, volume);
      }
   }

   @Override
   public void setPosition(float position) {
      if (this.type != LinkedMusic.Type.GME) {
         this.currMusic.setPosition(position);
      }
   }

   @Override
   public float getPosition() {
      return this.type == LinkedMusic.Type.GME ? 0.0F : this.currMusic.getPosition();
   }

   @Override
   public void dispose() {
      if (this.type != LinkedMusic.Type.GME) {
         this.music1.dispose();
         if (this.music2 != null) {
            this.music2.dispose();
         }
      }
   }

   @Override
   public void setOnCompletionListener(OnCompletionListener listener) {
      if (this.type != LinkedMusic.Type.GME) {
         this.currMusic.setOnCompletionListener(listener);
      }
   }

   public enum Type {
      NORMAL,
      GME;
   }
}
