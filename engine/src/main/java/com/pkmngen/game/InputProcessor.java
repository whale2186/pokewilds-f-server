package com.pkmngen.game;

import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.Input.Keys;
import com.badlogic.gdx.math.Vector2;

class InputProcessor extends Action {
   public Action.Layer layer = Action.Layer.map_5000;
   public static boolean acceptInput = true;
   public static boolean upPressed = false;
   public static boolean downPressed = false;
   public static boolean leftPressed = false;
   public static boolean rightPressed = false;
   public static boolean aPressed = false;
   public static boolean bPressed = false;
   public static boolean startPressed = false;
   public static boolean upJustPressed = false;
   public static boolean downJustPressed = false;
   public static boolean leftJustPressed = false;
   public static boolean rightJustPressed = false;
   public static boolean aJustPressed = false;
   public static boolean bJustPressed = false;
   public static boolean startJustPressed = false;
   public static boolean lPressed = false;
   public static boolean lJustPressed = false;
   public static boolean rPressed = false;
   public static boolean rJustPressed = false;
   public static boolean f1Pressed = false;
   public static boolean f1JustPressed = false;
   public static boolean tPressed = false;
   public static boolean tJustPressed = false;
   Vector2 touchLoc = new Vector2();
   public static int keyboardA = Keys.Z;
   public static int keyboardB = 52;
   public static int keyboardLeft = 21;
   public static int keyboardRight = 22;
   public static int keyboardUp = 19;
   public static int keyboardDown = 20;
   public static int keyboardStart = Keys.ENTER;
   public static int keyboardL = 31;
   public static int keyboardR = 50;
   boolean gamepadA;
   boolean gamepadB;
   boolean gamepadLeft;
   boolean gamepadRight;
   boolean gamepadUp;
   boolean gamepadDown;
   boolean gamepadStart;
   boolean gamepadL;
   boolean gamepadR;
   float gamepadAxisLeftX;
   float gamepadAxisLeftY;
   float gamepadAxisRightX;
   float gamepadAxisRightY;
   public static double gamepadMinAxis = 0.3;
   public static int gamepadA1;
   public static int gamepadA2;
   public static int gamepadB1;
   public static int gamepadB2;

   static boolean menuConfirmJustPressed() {
      return aJustPressed || startJustPressed
         || Gdx.input.isKeyJustPressed(keyboardA)
         || Gdx.input.isKeyJustPressed(Keys.ENTER)
         || Gdx.input.isKeyJustPressed(Keys.SPACE)
         || Gdx.input.isKeyJustPressed(Keys.DPAD_CENTER)
         || Gdx.input.isKeyJustPressed(Keys.BUTTON_A)
         || (!DrawSetupMenu.isTyping && (Gdx.input.isKeyJustPressed(Keys.Z) || Gdx.input.isKeyJustPressed(Keys.J)));
   }

   public static void configureGamepad(com.badlogic.gdx.controllers.Controller controller) {
      if (controller == null) return;
      Game.gamepad = controller;
      try {
         com.badlogic.gdx.controllers.ControllerMapping mapping = controller.getMapping();
         if (mapping != null) {
            if (gamepadA1 == 0 && gamepadA2 == 0) {
               gamepadA1 = mapping.buttonA;
               gamepadA2 = mapping.buttonX;
            }
            if (gamepadB1 == 0 && gamepadB2 == 0) {
               gamepadB1 = mapping.buttonB;
               gamepadB2 = mapping.buttonY;
            }
         }
      } catch (Exception e) {
         e.printStackTrace();
      }
   }

   InputProcessor() {
      super();
   }

   static void clearControls() {
      upPressed = downPressed = leftPressed = rightPressed = aPressed = bPressed = startPressed = lPressed = rPressed = f1Pressed = tPressed = false;
      upJustPressed = downJustPressed = leftJustPressed = rightJustPressed = aJustPressed = bJustPressed = startJustPressed = lJustPressed = rJustPressed = f1JustPressed = tJustPressed = false;
   }

   private static boolean isTouchInside(Game game, com.badlogic.gdx.graphics.g2d.Sprite sprite) {
      if (!DrawMobileControls.visible || sprite == null) return false;
      com.badlogic.gdx.math.Rectangle rect = sprite.getBoundingRectangle();
      float pad = 10.0F;
      float rx = rect.x - pad;
      float ry = rect.y - pad;
      float rw = rect.width + pad * 2.0F;
      float rh = rect.height + pad * 2.0F;

      for (int i = 0; i < 5; i++) {
         if (Gdx.input.isTouched(i)) {
            float rawX = Gdx.input.getX(i);
            float rawY = game.currScreen.y - Gdx.input.getY(i);
            if (sprite != DrawMobileControls.f1Sprite && sprite != DrawMobileControls.chatSprite) {
               if (game.coop != null && game.coop.hud.isTouchInsideHud(rawX, rawY)) continue;
               if (game.coop == null && game.localHud != null && game.localHud.isTouchInsideHud(rawX, rawY)) continue;
            }

            float tx, ty;
            if (game.currScreen.x >= game.currScreen.y) {
               float scale = 144.0F / game.currScreen.y;
               int menuWidth = Math.round(144.0F * game.currScreen.x / game.currScreen.y);
               int offsetX = (menuWidth - 160) / 2;
               tx = Gdx.input.getX(i) * scale - offsetX;
               ty = (game.currScreen.y - Gdx.input.getY(i)) * scale;
            } else {
               float scaleX = 160.0F / game.currScreen.x;
               int menuHeight = Math.round(160.0F * game.currScreen.y / game.currScreen.x);
               int offsetY = (menuHeight - 144) / 2;
               tx = Gdx.input.getX(i) * scaleX;
               ty = (game.currScreen.y - Gdx.input.getY(i)) * scaleX - offsetY;
            }
            if (tx >= rx && tx <= rx + rw && ty >= ry && ty <= ry + rh) {
               return true;
            }
         }
      }
      return false;
   }

   @Override
   public void step(Game game) {
      if (game.coop != null && (game.coop.hud.blocksInput() || game.coop.spectator.blocksInput() || game.coop.privateEditPending())) { clearControls(); return; }
      if (game.coop == null && game.localHud != null && game.localHud.blocksInput()) { clearControls(); return; }
      if (acceptInput) {
         if (Gdx.input.isTouched() || Gdx.input.justTouched()) {
            DrawMobileControls.visible = true;
            float scaleX = 160.0F / game.currScreen.x;
            int offsetY = (int)((game.currScreen.y - 144.0F / scaleX) / 2.0F * scaleX);
            this.touchLoc.set(Gdx.input.getX() * scaleX, (game.currScreen.y - Gdx.input.getY()) * scaleX - offsetY);
         } else {
            this.touchLoc.set(-1.0F, -1.0F);
         }

         if (Game.gamepad == null) {
            try {
               com.badlogic.gdx.controllers.Controller current = com.badlogic.gdx.controllers.Controllers.getCurrent();
               if (current != null) {
                  configureGamepad(current);
               }
            } catch (Exception ignored) {}
         }

         this.gamepadA = this.gamepadB = this.gamepadLeft = this.gamepadRight = this.gamepadUp = this.gamepadDown = this.gamepadStart = this.gamepadL = this.gamepadR = false;
         if (Game.gamepad != null) {
            com.badlogic.gdx.controllers.ControllerMapping mapping = Game.gamepad.getMapping();
            if (mapping != null) {
               if (Game.gamepad.getButton(gamepadA1) || Game.gamepad.getButton(gamepadA2) || Game.gamepad.getButton(mapping.buttonA)) {
                  this.gamepadA = true;
               }

               if (Game.gamepad.getButton(gamepadB1) || Game.gamepad.getButton(gamepadB2) || Game.gamepad.getButton(mapping.buttonB)) {
                  this.gamepadB = true;
               }

               if (Game.gamepad.getButton(mapping.buttonStart) || Game.gamepad.getButton(mapping.buttonBack)) {
                  this.gamepadStart = true;
               }

               if (Game.gamepad.getButton(mapping.buttonL1) || Game.gamepad.getButton(mapping.buttonL2)) {
                  this.gamepadL = true;
               }

               if (Game.gamepad.getButton(mapping.buttonR1) || Game.gamepad.getButton(mapping.buttonR2)) {
                  this.gamepadR = true;
               }

               if (Game.gamepad.getButton(mapping.buttonDpadLeft)) {
                  this.gamepadLeft = true;
               }

               if (Game.gamepad.getButton(mapping.buttonDpadRight)) {
                  this.gamepadRight = true;
               }

               if (Game.gamepad.getButton(mapping.buttonDpadUp)) {
                  this.gamepadUp = true;
               }

               if (Game.gamepad.getButton(mapping.buttonDpadDown)) {
                  this.gamepadDown = true;
               }

               this.gamepadAxisLeftX = Game.gamepad.getAxis(mapping.axisLeftX);
               this.gamepadAxisLeftY = Game.gamepad.getAxis(mapping.axisLeftY);
               if (this.gamepadAxisLeftX > gamepadMinAxis) {
                  this.gamepadRight = true;
               } else if (this.gamepadAxisLeftX < -gamepadMinAxis) {
                  this.gamepadLeft = true;
               }

               if (this.gamepadAxisLeftY > gamepadMinAxis) {
                  this.gamepadDown = true;
               } else if (this.gamepadAxisLeftY < -gamepadMinAxis) {
                  this.gamepadUp = true;
               }

               this.gamepadAxisRightX = Game.gamepad.getAxis(mapping.axisRightX);
               this.gamepadAxisRightY = Game.gamepad.getAxis(mapping.axisRightY);
               if (this.gamepadAxisRightX > gamepadMinAxis) {
                  this.gamepadRight = true;
               } else if (this.gamepadAxisRightX < -gamepadMinAxis) {
                  this.gamepadLeft = true;
               }

               if (this.gamepadAxisRightY > gamepadMinAxis) {
                  this.gamepadDown = true;
               } else if (this.gamepadAxisRightY < -gamepadMinAxis) {
                  this.gamepadUp = true;
               }
            }
         }

         boolean controllerUsed = this.gamepadA || this.gamepadB || this.gamepadStart
                               || this.gamepadLeft || this.gamepadRight || this.gamepadUp || this.gamepadDown
                               || this.gamepadL || this.gamepadR;
         if (controllerUsed) {
            DrawMobileControls.visible = false;
         }

         boolean isTyping = DrawSetupMenu.isTyping;

         boolean kbUp = Gdx.input.isKeyPressed(keyboardUp) || Gdx.input.isKeyJustPressed(keyboardUp)
                     || Gdx.input.isKeyPressed(Keys.UP) || Gdx.input.isKeyJustPressed(Keys.UP)
                     || Gdx.input.isKeyPressed(Keys.DPAD_UP) || Gdx.input.isKeyJustPressed(Keys.DPAD_UP)
                     || (!isTyping && (Gdx.input.isKeyPressed(Keys.W) || Gdx.input.isKeyJustPressed(Keys.W)));
         boolean kbDown = Gdx.input.isKeyPressed(keyboardDown) || Gdx.input.isKeyJustPressed(keyboardDown)
                       || Gdx.input.isKeyPressed(Keys.DOWN) || Gdx.input.isKeyJustPressed(Keys.DOWN)
                       || Gdx.input.isKeyPressed(Keys.DPAD_DOWN) || Gdx.input.isKeyJustPressed(Keys.DPAD_DOWN)
                       || (!isTyping && (Gdx.input.isKeyPressed(Keys.S) || Gdx.input.isKeyJustPressed(Keys.S)));
         boolean kbLeft = Gdx.input.isKeyPressed(keyboardLeft) || Gdx.input.isKeyJustPressed(keyboardLeft)
                       || Gdx.input.isKeyPressed(Keys.LEFT) || Gdx.input.isKeyJustPressed(Keys.LEFT)
                       || Gdx.input.isKeyPressed(Keys.DPAD_LEFT) || Gdx.input.isKeyJustPressed(Keys.DPAD_LEFT)
                       || (!isTyping && (Gdx.input.isKeyPressed(Keys.A) || Gdx.input.isKeyJustPressed(Keys.A)));
         boolean kbRight = Gdx.input.isKeyPressed(keyboardRight) || Gdx.input.isKeyJustPressed(keyboardRight)
                        || Gdx.input.isKeyPressed(Keys.RIGHT) || Gdx.input.isKeyJustPressed(Keys.RIGHT)
                        || Gdx.input.isKeyPressed(Keys.DPAD_RIGHT) || Gdx.input.isKeyJustPressed(Keys.DPAD_RIGHT)
                        || (!isTyping && (Gdx.input.isKeyPressed(Keys.D) || Gdx.input.isKeyJustPressed(Keys.D)));
         boolean kbA = Gdx.input.isKeyPressed(keyboardA) || Gdx.input.isKeyJustPressed(keyboardA)
                    || Gdx.input.isKeyPressed(Keys.ENTER) || Gdx.input.isKeyJustPressed(Keys.ENTER)
                    || Gdx.input.isKeyPressed(Keys.DPAD_CENTER) || Gdx.input.isKeyJustPressed(Keys.DPAD_CENTER)
                    || Gdx.input.isKeyPressed(Keys.BUTTON_A) || Gdx.input.isKeyJustPressed(Keys.BUTTON_A)
                    || (!isTyping && (Gdx.input.isKeyPressed(Keys.Z) || Gdx.input.isKeyJustPressed(Keys.Z)
                                   || Gdx.input.isKeyPressed(Keys.J) || Gdx.input.isKeyJustPressed(Keys.J)
                                   || Gdx.input.isKeyPressed(Keys.SPACE) || Gdx.input.isKeyJustPressed(Keys.SPACE)));
         boolean kbB = Gdx.input.isKeyPressed(keyboardB) || Gdx.input.isKeyJustPressed(keyboardB)
                    || Gdx.input.isKeyPressed(Keys.ESCAPE) || Gdx.input.isKeyJustPressed(Keys.ESCAPE)
                    || Gdx.input.isKeyPressed(Keys.BACKSPACE) || Gdx.input.isKeyJustPressed(Keys.BACKSPACE)
                    || Gdx.input.isKeyPressed(Keys.BACK) || Gdx.input.isKeyJustPressed(Keys.BACK)
                    || Gdx.input.isKeyPressed(Keys.BUTTON_B) || Gdx.input.isKeyJustPressed(Keys.BUTTON_B)
                    || (!isTyping && (Gdx.input.isKeyPressed(Keys.X) || Gdx.input.isKeyJustPressed(Keys.X)
                                   || Gdx.input.isKeyPressed(Keys.K) || Gdx.input.isKeyJustPressed(Keys.K)
                                   || Gdx.input.isKeyPressed(Keys.SHIFT_LEFT) || Gdx.input.isKeyJustPressed(Keys.SHIFT_LEFT)));
         boolean kbStart = Gdx.input.isKeyPressed(keyboardStart) || Gdx.input.isKeyJustPressed(keyboardStart)
                        || Gdx.input.isKeyPressed(Keys.ENTER) || Gdx.input.isKeyJustPressed(Keys.ENTER)
                        || Gdx.input.isKeyPressed(Keys.MENU) || Gdx.input.isKeyJustPressed(Keys.MENU)
                        || Gdx.input.isKeyPressed(Keys.BUTTON_START) || Gdx.input.isKeyJustPressed(Keys.BUTTON_START)
                        || (!isTyping && (Gdx.input.isKeyPressed(Keys.SPACE) || Gdx.input.isKeyJustPressed(Keys.SPACE)));
         boolean kbL = Gdx.input.isKeyPressed(keyboardL) || Gdx.input.isKeyJustPressed(keyboardL)
                    || Gdx.input.isKeyPressed(Keys.BUTTON_L1) || Gdx.input.isKeyJustPressed(Keys.BUTTON_L1)
                    || (!isTyping && (Gdx.input.isKeyPressed(Keys.C) || Gdx.input.isKeyJustPressed(Keys.C)
                                   || Gdx.input.isKeyPressed(Keys.Q) || Gdx.input.isKeyJustPressed(Keys.Q)));
         boolean kbR = Gdx.input.isKeyPressed(keyboardR) || Gdx.input.isKeyJustPressed(keyboardR)
                    || Gdx.input.isKeyPressed(Keys.BUTTON_R1) || Gdx.input.isKeyJustPressed(Keys.BUTTON_R1)
                    || (!isTyping && (Gdx.input.isKeyPressed(Keys.V) || Gdx.input.isKeyJustPressed(Keys.V)
                                   || Gdx.input.isKeyPressed(Keys.E) || Gdx.input.isKeyJustPressed(Keys.E)));

         boolean keyboardUsed = kbUp || kbDown || kbLeft || kbRight || kbA || kbB || kbStart || kbL || kbR;
         if (keyboardUsed && !isTyping) {
            DrawMobileControls.visible = false;
         }

         if (!kbUp && !this.gamepadUp && !isTouchInside(game, DrawMobileControls.upArrowSprite)) {
            upJustPressed = false;
            upPressed = false;
         } else {
            upJustPressed = false;
            if (!upPressed) {
               upJustPressed = true;
            }

            upPressed = true;
         }

         if (!kbDown && !this.gamepadDown && !isTouchInside(game, DrawMobileControls.downArrowSprite)) {
            downJustPressed = false;
            downPressed = false;
         } else {
            downJustPressed = false;
            if (!downPressed) {
               downJustPressed = true;
            }

            downPressed = true;
         }

         if (!kbLeft && !this.gamepadLeft && !isTouchInside(game, DrawMobileControls.leftArrowSprite)) {
            leftJustPressed = false;
            leftPressed = false;
         } else {
            leftJustPressed = false;
            if (!leftPressed) {
               leftJustPressed = true;
            }

            leftPressed = true;
         }

         if (!kbRight && !this.gamepadRight && !isTouchInside(game, DrawMobileControls.rightArrowSprite)) {
            rightJustPressed = false;
            rightPressed = false;
         } else {
            rightJustPressed = false;
            if (!rightPressed) {
               rightJustPressed = true;
            }

            rightPressed = true;
         }

         if (!kbA && !this.gamepadA && !isTouchInside(game, DrawMobileControls.aSprite)) {
            aJustPressed = false;
            aPressed = false;
         } else {
            aJustPressed = false;
            if (!aPressed) {
               aJustPressed = true;
            }

            aPressed = true;
         }

         if (!kbB && !this.gamepadB && !isTouchInside(game, DrawMobileControls.bSprite)) {
            bJustPressed = false;
            bPressed = false;
         } else {
            bJustPressed = false;
            if (!bPressed) {
               bJustPressed = true;
            }

            bPressed = true;
         }

         if (!kbStart && !this.gamepadStart && !isTouchInside(game, DrawMobileControls.startSprite) && !isTouchInside(game, DrawMobileControls.selectSprite)) {
            startJustPressed = false;
            startPressed = false;
         } else {
            startJustPressed = false;
            if (!startPressed) {
               startJustPressed = true;
            }

            startPressed = true;
         }

         if (!kbL && !this.gamepadL && !isTouchInside(game, DrawMobileControls.lSprite)) {
            lJustPressed = false;
            lPressed = false;
         } else {
            lJustPressed = false;
            if (!lPressed) {
               lJustPressed = true;
            }

            lPressed = true;
         }

         if (!kbR && !this.gamepadR && !isTouchInside(game, DrawMobileControls.rSprite)) {
            rJustPressed = false;
            rPressed = false;
         } else {
            rJustPressed = false;
            if (!rPressed) {
               rJustPressed = true;
            }

            rPressed = true;
         }

         boolean kbF1 = Gdx.input.isKeyPressed(Keys.F1);
         if (!kbF1 && !isTouchInside(game, DrawMobileControls.f1Sprite)) {
            f1JustPressed = false;
            f1Pressed = false;
         } else {
            f1JustPressed = false;
            if (!f1Pressed) {
               f1JustPressed = true;
            }
            f1Pressed = true;
         }

         boolean kbT = !isTyping && Gdx.input.isKeyPressed(Keys.T);
         if (!kbT && !isTouchInside(game, DrawMobileControls.chatSprite)) {
            tJustPressed = false;
            tPressed = false;
         } else {
            tJustPressed = false;
            if (!tPressed) {
               tJustPressed = true;
            }
            tPressed = true;
         }
      }
   }

   @Override
   public String getCamera() {
      return "map";
   }

   @Override
   public Action.Layer getLayer() {
      return this.layer;
   }
}
