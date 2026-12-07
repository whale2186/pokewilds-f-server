package com.pkmngen.game;

import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.graphics.Color;
import com.badlogic.gdx.graphics.Pixmap;
import com.badlogic.gdx.graphics.Texture;
import com.badlogic.gdx.graphics.g2d.Sprite;
import com.pkmngen.game.util.TextureCache;

public class DrawMobileControls extends Action {
   public static boolean visible = true;
   public static Sprite upArrowSprite = new Sprite();
   public static Sprite downArrowSprite = new Sprite();
   public static Sprite leftArrowSprite = new Sprite();
   public static Sprite rightArrowSprite = new Sprite();
   public static Sprite aSprite = new Sprite();
   public static Sprite bSprite = new Sprite();
   public static Sprite startSprite = new Sprite();
   public static Sprite selectSprite = new Sprite();
   public static Sprite lSprite = new Sprite();
   public static Sprite rSprite = new Sprite();
   public static Sprite f1Sprite = new Sprite();
   public static Sprite chatSprite = new Sprite();

   private static Texture buttonATexture;
   private static Texture buttonBTexture;
   private static Texture pillButtonTexture;
   private static Texture shoulderLTexture;
   private static Texture shoulderRTexture;
   private static Texture f1Texture;
   private static Texture chatTexture;

   public DrawMobileControls(Game game) {
      super();
      Texture arrowTex = TextureCache.get(Gdx.files.internal("gb_arrow2.png"));
      upArrowSprite = new Sprite(arrowTex, 0, 0, 24, 24);
      downArrowSprite = new Sprite(arrowTex, 0, 0, 24, 24);
      downArrowSprite.flip(false, true);
      rightArrowSprite = new Sprite(arrowTex, 0, 0, 24, 24);
      rightArrowSprite.rotate90(true);
      leftArrowSprite = new Sprite(arrowTex, 0, 0, 24, 24);
      leftArrowSprite.rotate90(false);

      if (buttonATexture == null) {
         createButtonTextures();
      }

      aSprite = new Sprite(buttonATexture);
      bSprite = new Sprite(buttonBTexture);
      startSprite = new Sprite(pillButtonTexture);
      selectSprite = new Sprite(pillButtonTexture);
      lSprite = new Sprite(shoulderLTexture);
      rSprite = new Sprite(shoulderRTexture);
      f1Sprite = new Sprite(f1Texture);
      chatSprite = new Sprite(chatTexture);

      float alpha = 0.85F;
      upArrowSprite.setAlpha(alpha);
      downArrowSprite.setAlpha(alpha);
      leftArrowSprite.setAlpha(alpha);
      rightArrowSprite.setAlpha(alpha);
      aSprite.setAlpha(alpha);
      bSprite.setAlpha(alpha);
      startSprite.setAlpha(alpha);
      selectSprite.setAlpha(alpha);
      lSprite.setAlpha(alpha);
      rSprite.setAlpha(alpha);
      f1Sprite.setAlpha(alpha);
      chatSprite.setAlpha(alpha);
   }

   private static void createButtonTextures() {
      buttonATexture = createCircleButton("A", new Color(0.60F, 0.12F, 0.28F, 0.90F));
      buttonBTexture = createCircleButton("B", new Color(0.60F, 0.12F, 0.28F, 0.90F));
      pillButtonTexture = createPillButton(24, 10, new Color(0.20F, 0.20F, 0.22F, 0.85F));
      shoulderLTexture = createShoulderButton("L", 26, 14, new Color(0.25F, 0.25F, 0.28F, 0.85F));
      shoulderRTexture = createShoulderButton("R", 26, 14, new Color(0.25F, 0.25F, 0.28F, 0.85F));
      f1Texture = createShoulderButton("F1", 26, 14, new Color(0.25F, 0.25F, 0.28F, 0.85F));
      chatTexture = createShoulderButton("T", 26, 14, new Color(0.25F, 0.25F, 0.28F, 0.85F));
   }

   private static Texture createCircleButton(String letter, Color fillColor) {
      int size = 26;
      Pixmap p = new Pixmap(size, size, Pixmap.Format.RGBA8888);
      int center = size / 2;
      // Dark outer border
      p.setColor(0.10F, 0.10F, 0.12F, 0.90F);
      p.fillCircle(center, center, center - 1);
      // Main button body
      p.setColor(fillColor);
      p.fillCircle(center, center, center - 3);
      // Highlight rim
      p.setColor(1.0F, 1.0F, 1.0F, 0.25F);
      p.drawCircle(center, center, center - 3);

      // Letter bitmap (white pixel art)
      p.setColor(Color.WHITE);
      drawLetter(p, letter, center - 3, center - 4);

      Texture tex = new Texture(p);
      p.dispose();
      return tex;
   }

   private static Texture createPillButton(int width, int height, Color fillColor) {
      Pixmap p = new Pixmap(width, height, Pixmap.Format.RGBA8888);
      p.setColor(0.10F, 0.10F, 0.12F, 0.90F);
      p.fillRectangle(1, 1, width - 2, height - 2);
      p.setColor(fillColor);
      p.fillRectangle(2, 2, width - 4, height - 4);
      p.setColor(1.0F, 1.0F, 1.0F, 0.20F);
      p.drawRectangle(2, 2, width - 4, height - 4);

      Texture tex = new Texture(p);
      p.dispose();
      return tex;
   }

   private static Texture createShoulderButton(String label, int width, int height, Color fillColor) {
      Pixmap p = new Pixmap(width, height, Pixmap.Format.RGBA8888);
      p.setColor(0.10F, 0.10F, 0.12F, 0.90F);
      p.fillRectangle(1, 1, width - 2, height - 2);
      p.setColor(fillColor);
      p.fillRectangle(2, 2, width - 4, height - 4);
      p.setColor(1.0F, 1.0F, 1.0F, 0.25F);
      p.drawRectangle(2, 2, width - 4, height - 4);

      p.setColor(Color.WHITE);
      drawLetter(p, label, width / 2 - 3, height / 2 - 4);

      Texture tex = new Texture(p);
      p.dispose();
      return tex;
   }

   private static void drawLetter(Pixmap p, String letter, int x, int y) {
      if ("A".equals(letter)) {
         int[] row = {
            0b0110,
            0b1001,
            0b1001,
            0b1111,
            0b1001,
            0b1001,
            0b1001
         };
         drawBitmap(p, row, 4, 7, x + 1, y);
      } else if ("B".equals(letter)) {
         int[] row = {
            0b1110,
            0b1001,
            0b1001,
            0b1110,
            0b1001,
            0b1001,
            0b1110
         };
         drawBitmap(p, row, 4, 7, x + 1, y);
      } else if ("L".equals(letter)) {
         int[] row = {
            0b1000,
            0b1000,
            0b1000,
            0b1000,
            0b1000,
            0b1000,
            0b1111
         };
         drawBitmap(p, row, 4, 7, x + 1, y);
      } else if ("R".equals(letter)) {
         int[] row = {
            0b1110,
            0b1001,
            0b1001,
            0b1110,
            0b1010,
            0b1001,
            0b1001
         };
         drawBitmap(p, row, 4, 7, x + 1, y);
      } else if ("F1".equals(letter)) {
         int[] rowF = {
            0b1111,
            0b1000,
            0b1000,
            0b1110,
            0b1000,
            0b1000,
            0b1000
         };
         int[] row1 = {
            0b010,
            0b110,
            0b010,
            0b010,
            0b010,
            0b010,
            0b111
         };
         drawBitmap(p, rowF, 4, 7, 7, 3);
         drawBitmap(p, row1, 3, 7, 14, 3);
      } else if ("T".equals(letter)) {
         int[] rowT = {
            0b11111,
            0b00100,
            0b00100,
            0b00100,
            0b00100,
            0b00100,
            0b00100
         };
         drawBitmap(p, rowT, 5, 7, 10, 3);
      }
   }

   private static void drawBitmap(Pixmap p, int[] rows, int width, int height, int startX, int startY) {
      for (int r = 0; r < height; r++) {
         for (int c = 0; c < width; c++) {
            if (((rows[r] >> (width - 1 - c)) & 1) == 1) {
               p.drawPixel(startX + c, startY + r);
            }
         }
      }
   }

   public static void updatePositions(Game game) {
      float width = game.currScreen.x;
      float height = game.currScreen.y;
      if (width <= 0 || height <= 0) return;

      if (width >= height) {
         // Landscape mode
         int menuWidth = Math.round(144.0F * width / height);
         int offsetX = (menuWidth - 160) / 2;

         float leftCenter = -offsetX / 2.0F;
         if (leftCenter > -26.0F) leftCenter = -26.0F;
         if (leftCenter < -offsetX + 30.0F) leftCenter = -offsetX + 30.0F;

         float rightCenter = 160.0F + offsetX / 2.0F;
         if (rightCenter < 186.0F) rightCenter = 186.0F;
         if (rightCenter > 160.0F + offsetX - 30.0F) rightCenter = 160.0F + offsetX - 30.0F;

         float dpadY = 50.0F;
         upArrowSprite.setPosition(leftCenter - 12.0F, dpadY + 20.0F);
         downArrowSprite.setPosition(leftCenter - 12.0F, dpadY - 20.0F);
         leftArrowSprite.setPosition(leftCenter - 32.0F, dpadY);
         rightArrowSprite.setPosition(leftCenter + 8.0F, dpadY);

         lSprite.setPosition(-offsetX + 6.0F, 122.0F);
         f1Sprite.setPosition(-offsetX + 36.0F, 122.0F);
         chatSprite.setPosition(160.0F + offsetX - 62.0F, 122.0F);
         rSprite.setPosition(160.0F + offsetX - 32.0F, 122.0F);

         float actionY = 46.0F;
         bSprite.setPosition(rightCenter - 26.0F, actionY - 6.0F);
         aSprite.setPosition(rightCenter + 2.0F, actionY + 14.0F);

         selectSprite.setPosition(leftCenter - 12.0F, 8.0F);
         startSprite.setPosition(rightCenter - 12.0F, 8.0F);
      } else {
         // Portrait mode
         int menuHeight = Math.round(160.0F * height / width);
         int offsetY = (menuHeight - 144) / 2;
         float bottomCenterY = -offsetY / 2.0F;

         upArrowSprite.setPosition(32.0F - 12.0F, bottomCenterY + 20.0F);
         downArrowSprite.setPosition(32.0F - 12.0F, bottomCenterY - 20.0F);
         leftArrowSprite.setPosition(32.0F - 32.0F, bottomCenterY);
         rightArrowSprite.setPosition(32.0F + 8.0F, bottomCenterY);

         bSprite.setPosition(106.0F, bottomCenterY - 6.0F);
         aSprite.setPosition(132.0F, bottomCenterY + 14.0F);

         selectSprite.setPosition(56.0F, -offsetY + 10.0F);
         startSprite.setPosition(86.0F, -offsetY + 10.0F);

         lSprite.setPosition(4.0F, -offsetY + 10.0F);
         rSprite.setPosition(130.0F, -offsetY + 10.0F);

         f1Sprite.setPosition(6.0F, 144.0F + offsetY - 18.0F);
         chatSprite.setPosition(160.0F - 32.0F, 144.0F + offsetY - 18.0F);
      }
   }

   @Override
   public void firstStep(Game game) {
      updatePositions(game);
   }

   @Override
   public void step(Game game) {
      if (!visible) return;
      updatePositions(game);
      upArrowSprite.draw(game.uiBatch);
      downArrowSprite.draw(game.uiBatch);
      leftArrowSprite.draw(game.uiBatch);
      rightArrowSprite.draw(game.uiBatch);
      aSprite.draw(game.uiBatch);
      bSprite.draw(game.uiBatch);
      startSprite.draw(game.uiBatch);
      selectSprite.draw(game.uiBatch);
      lSprite.draw(game.uiBatch);
      rSprite.draw(game.uiBatch);
      f1Sprite.draw(game.uiBatch);
      chatSprite.draw(game.uiBatch);
   }

   @Override
   public String getCamera() {
      return "gui";
   }

   @Override
   public Action.Layer getLayer() {
      return Action.Layer.gui_0;
   }
}
