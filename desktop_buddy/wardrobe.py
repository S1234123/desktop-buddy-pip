"""The wardrobe window: live preview, category tabs, item cards, equip / remove / reset.

Everything is drawn on one Canvas in the same pixel-art style as the speech bubble and menu.
Hit-testing is done by geometry (``self._hits``) rather than canvas tag bindings, so redrawing
items under the mouse never causes enter/leave flicker.

The preview uses ``SpriteBank.photo`` - the very same compositor as the desktop pet - so
what you see here is exactly what Pip will look like.
"""
from __future__ import annotations

import logging
import math
import random
import time
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional

from . import accessory_renderer, achievements, config, placeholder, style
from .catalog import (BALLS, CATEGORIES, CATEGORY_TAB, CATEGORY_TITLE, COLOURS, EFFECTS, HATS, ITEM_BY_ID,
                      OUTFITS, RARITY_COLOR, RARITY_LABEL, Item, Loadout, items_in)
from .ball import BALL_STYLES, ball_frames, ball_pixmap
from .config import UiMetrics
from .customisation import Profile
from .effects import EffectEmitter, EffectsLayer
from .pixel_window import PixelWindow
from .sprites import SpriteBank, pixmap_to_photo
from .theme import T

log = logging.getLogger(__name__)

# Palette (extends style.py - same greens as the menu and bubbles)
BG = "#cfeab9"                # classic-palette values; wrapped with T.c(...) when drawn
PANEL = "#eaf8dc"
TEXT = "#26402e"
DIM = "#7f9a85"
CARD = "#fbfef5"
CARD_HOVER = "#ffffff"
CARD_LOCKED = "#d3dacd"
GOOD = "#3f9b57"
BAD = "#b9524b"
GLOW_A, GLOW_B = "#ffd34d", "#fff0a8"
SKY = ("#c9ecfb", "#d6f1fb", "#e4f6fb")
GRASS = ("#a9de92", "#98d283")

W, H = 820, 566


class Wardrobe:
    def __init__(self, root: tk.Tk, bank: SpriteBank, profile: Profile, metrics: UiMetrics,
                 on_close: Callable[[], None], rng: Optional[random.Random] = None) -> None:
        self.root, self.bank, self.profile, self.metrics = root, bank, profile, metrics
        self._on_close = on_close
        self.f = metrics.factor
        self.cat = HATS
        self.sel: Optional[str] = None
        self.hover: Optional[tuple[str, str]] = None
        self._confirm_reset_until = 0.0
        self._hits: list[tuple[tuple[int, int, int, int], str, str]] = []
        self._thumbs: dict[tuple, tk.PhotoImage] = {}
        self._icons: dict[str, tk.PhotoImage] = {}
        self._pop = 0
        self._bounce = 0
        self._tick_n = 0
        self._toast_job: Optional[str] = None
        self._after: Optional[str] = None
        self._closed = False

        self.chrome = PixelWindow(root, metrics, W, H, title="Desktop Buddy", on_close=self.close)
        self.win, self.canvas = self.chrome.win, self.chrome.canvas
        fam = style.pick_font_family(root)
        self.font = tkfont.Font(root=root, family=fam, size=-self.S(13), weight="bold")
        self.font_small = tkfont.Font(root=root, family=fam, size=-self.S(11))
        self.font_tiny = tkfont.Font(root=root, family=fam, size=-self.S(9), weight="bold")
        self.font_big = tkfont.Font(root=root, family=fam, size=-self.S(20), weight="bold")

        self.preview_layer = EffectsLayer(self.canvas, bank)
        self.emitter = EffectEmitter(self.preview_layer, self._frog_box, rng or random.Random())
        self._prev_scale = max(1, round(7 * self.f))

        self._build_icons()
        self._draw_stage()
        self.refresh()
        self._pop_in()

        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", lambda e: self._set_hover(None))
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Double-Button-1>", self._on_double)
        self.win.bind("<Escape>", lambda e: self.close())
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        profile.on_change.append(self._profile_changed)
        T.add_listener(self._retheme)
        self.canvas.configure(bg=T.c(BG))
        profile.on_unlock.append(self._unlocked)
        self.win.focus_force()
        self._tick()

    # ------------------------------------------------------------------ helpers
    def S(self, v: float) -> int:
        return round(v * self.f)

    def lift(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        T.remove_listener(self._retheme)
        if self._after:
            self.win.after_cancel(self._after)
        for lst, cb in ((self.profile.on_change, self._profile_changed), (self.profile.on_unlock, self._unlocked)):
            if cb in lst:
                lst.remove(cb)
        self.win.destroy()
        self._on_close()

    def _box(self, x0, y0, x1, y1, border, fill, tags=("ui",), u=2):
        u = self.S(u)
        style.pixel_box(self.canvas, x0, y0, x1, y1, u, border, tags)
        style.pixel_box(self.canvas, x0 + u, y0 + u, x1 - u, y1 - u, u, fill, tags)

    def _text(self, x, y, text, font=None, fill=None, anchor="w", width=0, tags=("ui",), justify="left"):
        return self.canvas.create_text(x, y, text=text, font=font or self.font, fill=fill or T.c(TEXT), anchor=anchor,
                                       width=width, tags=tags, justify=justify)

    def _selected_item(self) -> Optional[Item]:
        return ITEM_BY_ID.get(self.sel) if self.sel else None

    # ------------------------------------------------------------------ icons / thumbnails
    def _build_icons(self) -> None:
        tee = ["..ooo..ooo..", ".oXXXooXXXo.", "oXXXXXXXXXXo", "oXXoXXXXoXXo", "ooXoXXXXoXoo",
               "..oXXXXXXo..", "..oXXXXXXo..", "..oXXXXXXo..", "..oooooooo.."]
        pix = [[{"o": T.c(style.OUTLINE), "X": "#5aa9e6"}.get(c) for c in row] for row in tee]
        s = max(1, self.S(1.5))                                # small enough for five tabs
        self._icons[OUTFITS] = pixmap_to_photo(self.root, pix, s)
        self._icons[HATS] = pixmap_to_photo(self.root, accessory_renderer.item_art("cap"), s)
        self._icons[BALLS] = pixmap_to_photo(self.root, ball_pixmap(0.5, self.profile.ball_style), max(1, self.S(1.5)))

    def _thumb(self, item: Item) -> tk.PhotoImage:
        locked = not self.profile.is_unlocked(item.id)
        key = (item.id, locked)
        img = self._thumbs.get(key)
        if img is None:
            scale = max(2, self.S(3))
            if item.category == BALLS:
                pix = ball_pixmap(0.5, item.id)
                scale = max(3, self.S(5))
            elif item.category == EFFECTS:
                pix = placeholder.build_effects()[{"hearts": "heart", "sparkles": "sparkle", "bubbles": "bubble"}[item.id]]
                scale = max(3, self.S(6))
            elif item.category == COLOURS:
                pix = self.bank.render_pixmap("idle_a", Loadout(item.id, ()))
            elif item.category == OUTFITS:
                pix = self.bank.render_pixmap("idle_a", Loadout(self.profile.colour, (item.id,)))   # worn on Pip's colour
            else:
                pix = self.bank.render_pixmap("idle_a", Loadout(self.profile.colour, (item.id,)))   # worn on Pip's colour
                pix = [row[2:30] for row in pix[2:25]]          # crop to head + chest
            if item.category in (OUTFITS, COLOURS):
                pix = [row[1:31] for row in pix[5:31]]          # trim empty rows so the name isn't overlapped
            if locked:
                pix = accessory_renderer.silhouette(pix, T.c("#c4cdc1"), T.c("#a3ae9f"))
            img = self._thumbs[key] = pixmap_to_photo(self.root, pix, scale)
        return img

    # ------------------------------------------------------------------ static stage (left)
    def _draw_themed_static(self) -> None:
        S = self.S
        self.canvas.delete("themed")
        self._text(S(24), S(30), "Pip's Wardrobe", self.font_big, T.c(style.OUTLINE), tags=("static", "themed"))
        self._box(S(20), S(60), S(300), S(546), T.c(style.OUTLINE), T.c(PANEL), ("static", "themed"))
        self.canvas.tag_lower("themed")                        # the panel sits under the scene

    def _retheme(self) -> None:
        """Sprite colour changed: redraw frame, panel, icons, thumbnails and cards in the new colours."""
        if self._closed:
            return
        self.chrome.retheme()
        self.canvas.configure(bg=T.c(BG))
        self._draw_themed_static()
        self.canvas.itemconfigure(self.pname, fill=T.c(TEXT))
        self._build_icons()
        self._thumbs.clear()
        self.refresh()

    def _draw_stage(self) -> None:
        c, S = self.canvas, self.S
        self._draw_themed_static()
        x0, y0, x1, y1 = S(30), S(70), S(290), S(420)
        step = (S(220) - y0) // 3
        for i, col in enumerate(SKY):
            c.create_rectangle(x0, y0 + i * step, x1, y0 + (i + 1) * step + 1, fill=col, outline="", tags=("static",))
        c.create_rectangle(x0, S(220), x1, S(330), fill=SKY[2], outline="", tags=("static",))
        c.create_rectangle(x0, S(330), x1, y1, fill=GRASS[0], outline="", tags=("static",))
        for i in range(0, 260, 20):                                     # grass tufts
            c.create_rectangle(x0 + S(i + 4), S(330), x0 + S(i + 12), S(334), fill=GRASS[1], outline="", tags=("static",))
        for cx, cy in ((60, 120), (230, 95), (180, 160)):               # little pixel clouds
            c.create_rectangle(S(cx), S(cy), S(cx + 34), S(cy + 8), fill="#ffffff", outline="", tags=("static",))
            c.create_rectangle(S(cx + 8), S(cy - 6), S(cx + 24), S(cy), fill="#ffffff", outline="", tags=("static",))
        self.shadow = c.create_oval(S(105), S(374), S(215), S(392), fill="#86c474", outline="", tags=("static",))
        self.pfrog = c.create_image(S(160), S(392), anchor="s", image=self.bank.photo("idle_a", None, self._prev_scale))
        self.pball = c.create_image(S(250), S(380), anchor="s", state="hidden")
        self._ball_imgs: dict[tuple, tk.PhotoImage] = {}
        self._ball_style = None
        self.pname = self._text(S(160), S(448), "", self.font, T.c(TEXT), "center", S(250), ("pinfo",), "center")
        self.pstate = self._text(S(160), S(488), "", self.font_small, T.c(DIM), "center", S(250), ("pinfo",), "center")

    def _frog_box(self) -> tuple[float, float, float, float]:
        x, y = self.canvas.coords(self.pfrog)
        w = h = 32 * self._prev_scale
        return x - w / 2, y - h, x + w / 2, y

    # ------------------------------------------------------------------ full redraw
    def refresh(self) -> None:
        self.canvas.delete("ui")
        self._hits = []
        self._draw_header()
        self._draw_tabs()
        self._draw_grid()
        self._draw_info()
        self._draw_buttons()
        self._update_preview()
        self.canvas.tag_raise("fx")

    def _draw_header(self) -> None:
        have, total = self.profile.count_unlocked()
        self._text(self.S(796), self.S(30), f"Unlocked {have} / {total}", self.font_small, T.c(DIM), "e")

    def _draw_tabs(self) -> None:
        S = self.S
        for i, cat in enumerate(CATEGORIES):
            n = len(CATEGORIES)
            pitch = (480 + 6) / n
            x, y = S(320 + i * pitch), S(60)
            w, h = S(pitch - 6), S(54)
            active = cat == self.cat
            hov = self.hover == ("tab", cat)
            self._box(x, y + (0 if active else S(5)), x + w, y + h, T.c(style.OUTLINE),
                      T.c(style.MENU_HOVER) if active else (CARD_HOVER if hov else T.c(PANEL)))
            ix, iy = x + S(20), y + (S(27) if active else S(32))
            self._draw_icon(cat, ix, iy)
            self._text(x + S(38), iy, CATEGORY_TAB[cat], self.font_small, T.c(TEXT), "w")
            self._hits.append(((x, y, x + w, y + h), "tab", cat))
        self._text(S(320), S(134), CATEGORY_TITLE[self.cat], self.font, T.c(style.OUTLINE))
        items = items_in(self.cat)
        got = sum(1 for i in items if self.profile.is_unlocked(i.id))
        self._text(S(800), S(134), f"{got}/{len(items)} unlocked", self.font_small, T.c(DIM), "e")

    def _draw_icon(self, cat: str, cx: int, cy: int) -> None:
        c, S = self.canvas, self.S
        if cat in self._icons:
            c.create_image(cx, cy, image=self._icons[cat], tags=("ui",))
        elif cat == COLOURS:
            for dx, dy, col in ((-7, 3, "#ff8f8f"), (0, -5, "#ffd86b"), (7, 3, "#7fb8f2")):
                r = S(6)
                c.create_oval(cx + S(dx) - r, cy + S(dy) - r, cx + S(dx) + r, cy + S(dy) + r,
                              fill=col, outline=T.c(style.OUTLINE), width=S(2) // 2 or 1, tags=("ui",))
        else:
            c.create_image(cx, cy, image=self.bank.effect("sparkle"), tags=("ui",))

    # ------------------------------------------------------------------ item grid
    def _draw_grid(self) -> None:
        S = self.S
        for i, item in enumerate(items_in(self.cat)):
            x = S(320 + (i % 4) * 124)
            y = S(152 + (i // 4) * 130)
            self._card(item, x, y)
            self._hits.append(((x, y, x + S(108), y + S(118)), "card", item.id))

    def _card(self, item: Item, x: int, y: int) -> None:
        c, S = self.canvas, self.S
        tags = ("ui", "grid")
        locked = not self.profile.is_unlocked(item.id)
        equipped = self.profile.is_equipped(item)
        selected = item.id == self.sel
        hovered = self.hover == ("card", item.id)
        cw, ch = S(108), S(118)
        if hovered and not locked:
            y -= S(2)
        rar = RARITY_COLOR[item.rarity]
        if selected:
            style.pixel_box(c, x - S(4), y - S(4), x + cw + S(4), y + ch + S(4), S(2), GLOW_A, ("ui", "grid", "selglow"))
        self._box(x, y, x + cw, y + ch, rar if not locked else T.c("#9aa595"),
                  T.c(CARD_LOCKED) if locked else (CARD_HOVER if hovered else T.c(CARD)), tags)
        c.create_image(x + cw // 2, y + S(44), image=self._thumb(item), tags=tags)
        self._text(x + cw // 2, y + S(86), item.name, self.font_tiny, T.c(DIM) if locked else T.c(TEXT), "center", cw - S(10), tags, "center")
        # rarity strip
        c.create_rectangle(x + S(6), y + ch - S(22), x + cw - S(6), y + ch - S(7), fill=rar if not locked else T.c("#a9b3a5"),
                           outline="", tags=tags)
        self._text(x + cw // 2, y + ch - S(15), RARITY_LABEL[item.rarity].upper(), self.font_tiny, "#ffffff", "center", tags=tags)
        if locked:
            self._padlock(x + cw - S(20), y + S(18), tags)
        elif equipped:
            bx, by = x + cw - S(26), y + S(6)
            self._box(bx, by, bx + S(20), by + S(20), T.c("#2c7a43"), T.c(GOOD), tags, u=1)
            pts = [bx + S(5), by + S(10), bx + S(9), by + S(14), bx + S(16), by + S(6)]
            c.create_line(*pts, fill="#ffffff", width=S(2), tags=tags)

    def _padlock(self, cx: int, cy: int, tags) -> None:
        c, S = self.canvas, self.S
        c.create_arc(cx - S(6), cy - S(11), cx + S(6), cy + S(3), start=0, extent=180, style="arc",
                     outline=T.c("#6f7c6c"), width=S(2), tags=tags)
        c.create_rectangle(cx - S(8), cy - S(2), cx + S(8), cy + S(10), fill=T.c("#8a9886"), outline=T.c("#6f7c6c"), tags=tags)
        c.create_rectangle(cx - S(1), cy + S(2), cx + S(1), cy + S(6), fill=T.c("#e4eadf"), outline="", tags=tags)

    # ------------------------------------------------------------------ info panel
    def _draw_info(self) -> None:
        S = self.S
        self._box(S(320), S(414), S(800), S(480), T.c(style.OUTLINE), T.c(PANEL))
        item = self._selected_item()
        if item is None:
            self._text(S(336), S(447), "Pick an item to preview it on Pip. Double-click to wear it.",
                       self.font_small, T.c(DIM), "w", S(450))
            self._effects_toggle()
            return
        locked = not self.profile.is_unlocked(item.id)
        nm = self._text(S(336), S(430), item.name, self.font, T.c(TEXT))
        nx = self.canvas.bbox(nm)[2] + S(10)
        rar = RARITY_COLOR[item.rarity]
        label = RARITY_LABEL[item.rarity].upper()
        bw = self.font_tiny.measure(label) + S(14)
        self._box(nx, S(421), nx + bw, S(439), rar, rar, u=1)
        self._text(nx + bw // 2, S(430), label, self.font_tiny, "#ffffff", "center")
        if locked:
            ach = achievements.achievement_for_item(item.id)
            self._text(S(336), S(452), f"Locked  -  {ach.name}: {ach.description}", self.font_small, BAD, "w", S(440))
            frac = achievements.progress_fraction(ach, self.profile.stats)
            bx0, bx1, by = S(336), S(660), S(468)
            self._box(bx0, by - S(5), bx1, by + S(5), T.c(style.OUTLINE), T.c("#dfe8d8"), u=1)
            if frac > 0:
                self.canvas.create_rectangle(bx0 + S(3), by - S(3), bx0 + S(3) + (bx1 - bx0 - S(6)) * frac, by + S(3),
                                             fill=rar, outline="", tags=("ui",))
            self._text(bx1 + S(10), by, achievements.progress_text(ach, self.profile.stats), self.font_tiny, T.c(DIM))
            self._text(S(796), S(430), "Preview only", self.font_tiny, T.c(DIM), "e")
        else:
            state = "Equipped" if self.profile.is_equipped(item) else "Unlocked"
            self._text(S(796), S(430), state, self.font_small, T.c(GOOD), "e")
            self._text(S(336), S(456), item.desc, self.font_small, T.c(DIM), "w", S(450))
        self._effects_toggle()

    def _effects_toggle(self) -> None:
        if self.cat != EFFECTS:
            return
        S = self.S
        on = self.profile.effects_enabled
        x0, y0, x1, y1 = S(690), S(444), S(790), S(472)
        hov = self.hover == ("btn", "fxmaster")
        self._box(x0, y0, x1, y1, T.c(style.OUTLINE), (T.c(GOOD) if on else T.c("#c8d2c3")) if not hov else T.c(style.MENU_HOVER), u=1)
        self._text((x0 + x1) // 2, (y0 + y1) // 2, "Effects: ON" if on else "Effects: OFF", self.font_tiny,
                   "#ffffff" if on else T.c(TEXT), "center")
        self._hits.append(((x0, y0, x1, y1), "btn", "fxmaster"))

    # ------------------------------------------------------------------ buttons
    def _button_state(self) -> dict[str, tuple[str, bool]]:
        item = self._selected_item()
        locked = item is not None and not self.profile.is_unlocked(item.id)
        equipped = item is not None and self.profile.is_equipped(item)
        can_equip = item is not None and not locked and not equipped
        can_remove = item is not None and equipped and item.id not in ("classic", "ball_red")
        confirming = time.monotonic() < self._confirm_reset_until
        return {
            "equip": ("Locked" if locked else "Equip", can_equip),
            "remove": ("Remove", can_remove),
            "reset": ("Sure?" if confirming else "Reset", True),
            "back": ("Back", True),
        }

    def _draw_buttons(self) -> None:
        S = self.S
        for i, (name, (label, enabled)) in enumerate(self._button_state().items()):
            x, y = S(320 + i * 122), S(494)
            w, h = S(114), S(46)
            hov = enabled and self.hover == ("btn", name)
            primary = name == "equip" and enabled
            fill = T.c(style.MENU_HOVER) if hov else (T.c(GOOD) if primary else (T.c(PANEL) if enabled else T.c("#dbe3d5")))
            self._box(x, y, x + w, y + h, T.c(style.OUTLINE) if enabled else T.c("#aab5a5"), fill)
            self._text(x + w // 2, y + h // 2, label, self.font,
                       "#ffffff" if primary and not hov else (T.c(TEXT) if enabled else T.c("#9aa595")), "center")
            self._hits.append(((x, y, x + w, y + h), "btn", name))

    # ------------------------------------------------------------------ preview (left panel)
    def _update_preview(self) -> None:
        item = self._selected_item()
        loadout, effects = self.profile.preview_loadout(item)
        self._preview_loadout = loadout
        self._preview_frame()
        self._ball_style = self.profile.preview_ball(item) if (self.cat == BALLS or (item and item.category == BALLS)) else None
        enabled = self.profile.effects_enabled or (item is not None and item.category == EFFECTS)
        self.emitter.set_active(effects, enabled)
        if item is None:
            self.canvas.itemconfigure(self.pname, text="Pip's current look")
            self.canvas.itemconfigure(self.pstate, text="Select an item to try it on", fill=T.c(DIM))
        else:
            locked = not self.profile.is_unlocked(item.id)
            equipped = self.profile.is_equipped(item)
            self.canvas.itemconfigure(self.pname, text=f"Trying on: {item.name}" if not equipped else item.name)
            self.canvas.itemconfigure(self.pstate, text="Locked - preview only" if locked else
                                      ("Currently equipped" if equipped else "Not equipped yet"),
                                      fill=BAD if locked else (T.c(GOOD) if equipped else T.c(DIM)))

    def _ball_frame(self, now: float) -> None:
        """Show the previewed ball bouncing and spinning beside Pip (Balls tab only)."""
        if self._ball_style is None:
            self.canvas.itemconfigure(self.pball, state="hidden")
            return
        style_ = BALL_STYLES[self._ball_style]
        idx = int(now * 6) % 4
        key = (self._ball_style, idx)
        if key not in self._ball_imgs:
            self._ball_imgs[key] = pixmap_to_photo(self.root, ball_frames(self._ball_style)[idx], max(2, round(5 * self.f)))
        hop = abs(math.sin(now * 3.2 * (0.8 if style_.gravity < 1 else 1.0))) * self.S(46 * (1.25 if style_.bounce > 0.75 else 1.0))
        x, _ = self.canvas.coords(self.pfrog)
        self.canvas.itemconfigure(self.pball, image=self._ball_imgs[key], state="normal")
        self.canvas.coords(self.pball, x + 32 * self._prev_scale / 2 + self.S(8), self.S(388) - hop)
        self.canvas.tag_raise(self.pball)

    def _preview_frame(self) -> None:
        name = "idle_b" if int(time.monotonic() / 0.9) % 2 else "idle_a"
        self.canvas.itemconfigure(self.pfrog, image=self.bank.photo(name, self._preview_loadout, self._prev_scale))

    # ------------------------------------------------------------------ events
    def _hit(self, x: int, y: int) -> Optional[tuple[str, str]]:
        for (x0, y0, x1, y1), kind, payload in reversed(self._hits):
            if x0 <= x < x1 and y0 <= y < y1:
                if kind == "btn" and payload in self._button_state() and not self._button_state()[payload][1]:
                    return ("disabled", payload)
                return kind, payload
        return None

    def _set_hover(self, hit) -> None:
        if hit != self.hover:
            self.hover = hit
            self.canvas.configure(cursor="hand2" if hit and hit[0] in ("tab", "card", "btn") else "")
            self.refresh()

    def _on_motion(self, event) -> None:
        self._set_hover(self._hit(event.x, event.y))

    def _on_click(self, event) -> None:
        hit = self._hit(event.x, event.y)
        if not hit:
            return
        kind, payload = hit
        if kind == "tab":
            if payload != self.cat:
                self.cat, self.sel = payload, None
                self.refresh()
                self._pop_in()
        elif kind == "card":
            self.sel = payload
            self.refresh()
        elif kind == "btn":
            self._button(payload)
        elif kind == "disabled" and payload == "equip":
            self._toast("Still locked - see requirement below!")

    def _on_double(self, event) -> None:
        """Tk sends a quick second click as <Double-Button-1> *instead of* <Button-1>, so anything
        that isn't 'double-click a card to wear it' must still behave like a normal click."""
        hit = self._hit(event.x, event.y)
        if hit and hit[0] == "card" and self.profile.is_unlocked(hit[1]) and not self.profile.is_equipped(ITEM_BY_ID[hit[1]]):
            self.sel = hit[1]
            self._button("equip")
        else:
            self._on_click(event)

    def _button(self, name: str) -> None:
        item = self._selected_item()
        if name == "equip" and item and self.profile.equip(item.id):
            self._celebrate()
        elif name == "remove" and item:
            self.profile.unequip(item.id)
        elif name == "reset":
            if time.monotonic() < self._confirm_reset_until:
                self._confirm_reset_until = 0.0
                self.profile.reset()
                self.sel = None
                self._toast("Pip is back to the default look.")
            else:
                self._confirm_reset_until = time.monotonic() + 3.0
                self.refresh()
        elif name == "back":
            self.close()
        elif name == "fxmaster":
            self.profile.set_effects_enabled(not self.profile.effects_enabled)

    # ------------------------------------------------------------------ profile callbacks
    def _profile_changed(self) -> None:
        if not self._closed:
            self._thumbs.clear()
            self.refresh()

    def _unlocked_ids(self) -> set[str]:
        return {i for i in ITEM_BY_ID if self.profile.is_unlocked(i)}

    def _unlocked(self, items: list[Item], _achs) -> None:
        if not self._closed:
            self._toast("New unlock: " + ", ".join(i.name for i in items) + "!")

    # ------------------------------------------------------------------ small animations
    def _celebrate(self) -> None:
        self._bounce = 10
        x0, y0, x1, y1 = self._frog_box()
        for _ in range(5):
            self.preview_layer.spawn("sparkle", random.uniform(x0, x1), random.uniform(y0, y1 - (y1 - y0) * 0.3),
                                     vx=random.uniform(-25, 25), vy=random.uniform(-45, -15), life=0.7, kind="burst")

    def _pop_in(self) -> None:
        self.canvas.move("grid", 0, self.S(14))
        self._pop = 7

    def _toast(self, text: str) -> None:
        c, S = self.canvas, self.S
        c.delete("toast")
        w = min(S(340), self.font_small.measure(text) + S(40))
        x0 = S(490) - w // 2
        style.pixel_box(c, x0, S(12), x0 + w, S(46), S(2), "#b38a12", ("toast",))
        style.pixel_box(c, x0 + S(2), S(14), x0 + w - S(2), S(44), S(2), "#fff3b8", ("toast",))
        c.create_text(x0 + w // 2, S(29), text=text, font=self.font_small, fill="#6b4f08", tags=("toast",))
        if self._toast_job:
            self.win.after_cancel(self._toast_job)
        self._toast_job = self.win.after(3200, lambda: c.delete("toast"))

    def _tick(self) -> None:
        if self._closed:
            return
        try:
            self._tick_n += 1
            now = time.monotonic()
            if self._pop > 0:
                self.canvas.move("grid", 0, -self.S(2))
                self._pop -= 1
            if self._tick_n % 6 == 0:
                self.canvas.itemconfigure("selglow", fill=GLOW_A if (self._tick_n // 6) % 2 else GLOW_B)
            if self._tick_n % 3 == 0:
                self._preview_frame()
            self._ball_frame(now)
            x, _ = self.canvas.coords(self.pfrog)
            dy = -abs(math.sin(self._bounce / 10 * math.pi)) * self.S(14) if self._bounce else 0
            if self._bounce:
                self._bounce -= 1
            self.canvas.coords(self.pfrog, x, self.S(392) + dy)
            if self._confirm_reset_until and now >= self._confirm_reset_until:
                self._confirm_reset_until = 0.0
                self.refresh()
            self.emitter.update(now)
            self.preview_layer.update(now)
        except Exception:  # noqa: BLE001
            log.exception("Wardrobe tick failed")
        self._after = self.win.after(60, self._tick)
