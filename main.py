#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Rummikub – Base Game (2 joueurs en alternance, sans IA) avec interface Pygame.

Version adaptée pour:
- Afficher ergonomiquement jusqu'à 30–40 lignes sur la table via un SCROLL vertical.
- Afficher jusqu'à ~30 tuiles visibles en main via un chevalet sur 2 rangées (auto-fit).

Contrôles supplémentaires:
- Molette de la souris sur la ZONE TABLE: scroll vertical.
- Glisser la barre de défilement (thumb) à droite de la table pour scroller.

Dépendances :
    pip install pygame

Lancer :
    python rummikub_gui_scrollable.py

Notes importantes:
- Les coordonnées internes des tuiles sur la table restent en "espace contenu".
  On applique un offset de scroll uniquement à l'affichage et aux collisions.
- Le chevalet calcule automatiquement un pas d'espacement pour faire tenir
  1 ou 2 lignes de tuiles sans chevauchement (jusqu'à ~30 tuiles visibles).
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from enum import Enum, auto
from typing import List, Optional, Tuple, Dict

import pygame

# =====================
# Modèle : tuiles / règles Rummikub
# =====================

class Couleur(Enum):
    ROUGE = "R"  # visuel : rouge
    BLEU = "B"   # bleu
    NOIR = "N"   # noir
    ORANGE = "O" # orange

COLORS_ORDER = [Couleur.ROUGE, Couleur.BLEU, Couleur.NOIR, Couleur.ORANGE]

class MeldType(Enum):
    SUITE = auto()
    GROUPE = auto()

@dataclass(frozen=True)
class Tuile:
    couleur: Optional[Couleur]
    valeur: Optional[int]
    joker: bool
    uid: int

    def label(self) -> str:
        if self.joker:
            return f"J{self.uid:02d}"
        return f"{self.couleur.value}{self.valeur}#{self.uid:02d}"

    def court(self) -> str:
        return "J" if self.joker else f"{self.couleur.value}{self.valeur}"

# -------- validation --------

def valider_suite(tuiles: List[Tuile]) -> Optional[Tuple[int, int]]:
    if len(tuiles) < 3:
        return None
    non_j = [t for t in tuiles if not t.joker]
    if not non_j:
        return None
    couleurs = {t.couleur for t in non_j}
    if len(couleurs) != 1:
        return None
    valeurs = sorted(t.valeur for t in non_j)  # type: ignore
    for a, b in zip(valeurs, valeurs[1:]):
        if a == b:
            return None
    k = len(tuiles)
    jokers = sum(1 for t in tuiles if t.joker)
    for start in range(1, 14 - k + 1):
        end = start + k - 1
        target = set(range(start, end + 1))
        if not set(valeurs).issubset(target):
            continue
        missing = len(target) - len(valeurs)
        if missing == jokers:
            return (start, end)
    return None

def valider_groupe(tuiles: List[Tuile]) -> Optional[int]:
    if len(tuiles) < 3 or len(tuiles) > 4:
        return None
    non_j = [t for t in tuiles if not t.joker]
    if not non_j:
        return None
    valeurs = {t.valeur for t in non_j}
    if len(valeurs) != 1:
        return None
    v = next(iter(valeurs))
    couleurs = [t.couleur for t in non_j]
    if len(set(couleurs)) != len(couleurs):
        return None
    if len(non_j) + sum(1 for t in tuiles if t.joker) > 4:
        return None
    return int(v)  # type: ignore

def score_meld_suite(start: int, end: int) -> int:
    return (start + end) * (end - start + 1) // 2

def score_meld_groupe(v: int, size: int) -> int:
    return v * size

# =====================
# Génération du paquet & distribution
# =====================

def generer_jeu_complet(seed: Optional[int] = None) -> List[Tuile]:
    rng = random.Random(seed)
    tuiles: List[Tuile] = []
    uid = 0
    for _ in range(2):
        for c in COLORS_ORDER:
            for v in range(1, 14):
                tuiles.append(Tuile(c, v, False, uid)); uid += 1
    for _ in range(2):
        tuiles.append(Tuile(None, None, True, uid)); uid += 1
    rng.shuffle(tuiles)
    return tuiles

# =====================
# UI – Pygame
# =====================

# --- Constantes visuelles
W, H = 1280, 800
FPS = 60
BG_COLOR = (240, 240, 245)
TABLE_BG = (225, 228, 235)
RACK_BG = (208, 213, 221)
BTN_BG = (60, 80, 115)
BTN_BG_DISABLED = (140, 150, 165)
BTN_TXT = (255, 255, 255)
ERR_BG = (180, 60, 60)
OK_BG = (60, 150, 80)

# Légère réduction pour faire tenir plus d'éléments
TILE_W, TILE_H = 56, 78
TILE_RADIUS = 8
TILE_BORDER = (60, 60, 60)
TILE_FILL = (250, 250, 250)

COLOR_MAP = {
    Couleur.ROUGE: (200, 50, 50),
    Couleur.BLEU: (50, 100, 210),
    Couleur.NOIR: (30, 30, 30),
    Couleur.ORANGE: (220, 130, 10),
}

# Zones
TABLE_RECT = pygame.Rect(40, 80, W - 80, 460)  # Légèrement réduit pour laisser plus d'espace au chevalet
RACK_RECT = pygame.Rect(40, H - 220, W - 80, 180)  # Plus haut et plus grand pour 2 rangées
BTN_BAR = pygame.Rect(40, 20, W - 80, 44)
MSG_RECT = pygame.Rect(40, TABLE_RECT.bottom + 8, W - 80, 28)

ROW_HEIGHT = TILE_H + 10
ROW_GAP = 8
ROW_LEFT_X = TABLE_RECT.x + 12
CONTENT_TOP_PAD = 8

# Scrollbar
SCROLLBAR_W = 10
SCROLLBAR_MARGIN = 6

# --- Helpers visuels

def draw_rounded_rect(surface, rect, color, radius=10, width=0):
    pygame.draw.rect(surface, color, rect, width=width, border_radius=radius)

# =====================
# Widgets & Etat UI
# =====================

class Button:
    def __init__(self, label: str, x: int, y: int, w: int, h: int, key: str):
        self.rect = pygame.Rect(x, y, w, h)
        self.label = label
        self.key = key
        self.enabled = True

    def draw(self, screen, font):
        bg = BTN_BG if self.enabled else BTN_BG_DISABLED
        draw_rounded_rect(screen, self.rect, bg, radius=10)
        txt = font.render(self.label, True, BTN_TXT)
        screen.blit(txt, txt.get_rect(center=self.rect.center))

    def hit(self, pos) -> bool:
        return self.enabled and self.rect.collidepoint(pos)

class TileSprite:
    def __init__(self, tile: Tuile, x: int, y: int):
        self.tile = tile
        self.x = x  # coordonnées CONTENU (pas scrollées)
        self.y = y
        self.w = TILE_W
        self.h = TILE_H
        self.drag = False
        self.offx = 0
        self.offy = 0
        self.place = ("rack",)

    def rect(self) -> pygame.Rect:
        return pygame.Rect(int(self.x), int(self.y), self.w, self.h)

    def draw(self, screen, font_big, offset_y: int = 0):
        # offset_y: appliqué quand on dessine dans la zone TABLE (scroll)
        r = pygame.Rect(int(self.x), int(self.y - offset_y), self.w, self.h)
        draw_rounded_rect(screen, r, TILE_FILL, TILE_RADIUS)
        pygame.draw.rect(screen, TILE_BORDER, r, width=2, border_radius=TILE_RADIUS)
        if self.tile.joker:
            text = font_big.render("J", True, (120, 40, 140))
        else:
            color = COLOR_MAP[self.tile.couleur]
            text = font_big.render(str(self.tile.valeur), True, color)
        screen.blit(text, text.get_rect(center=r.center))

class MeldRow:
    def __init__(self, y: int):
        self.y = y  # coordonnée CONTENU
        self.tiles: List[TileSprite] = []

    def rect(self) -> pygame.Rect:
        return pygame.Rect(ROW_LEFT_X - 6, self.y - 6, TABLE_RECT.w - 24, ROW_HEIGHT)

    def layout(self):
        x = ROW_LEFT_X
        for ts in self.tiles:
            ts.x = x
            ts.y = self.y + 4
            x += TILE_W + 8

    def draw(self, screen, offset_y: int = 0):
        r = pygame.Rect(self.rect().x, self.rect().y - offset_y, self.rect().w, self.rect().h)
        pygame.draw.rect(screen, (245, 246, 250), r, border_radius=6)
        pygame.draw.rect(screen, (210, 214, 222), r, width=1, border_radius=6)

# =====================
# Etat logique du jeu
# =====================

@dataclass
class GameState:
    deck: List[Tuile]
    table_rows: List[List[Tuile]]
    hands: List[List[Tuile]]
    current: int
    initial_30_done: List[bool]

    def clone(self) -> "GameState":
        return GameState(list(self.deck), [list(r) for r in self.table_rows], [list(h) for h in self.hands], self.current, list(self.initial_30_done))

# =====================
# Conversion UI <-> état
# =====================

def tiles_from_rows(rows: List[MeldRow]) -> List[List[Tuile]]:
    return [[ts.tile for ts in row.tiles] for row in rows]

# =====================
# Validation des lignes de table
# =====================

def validate_table_rows(rows: List[List[Tuile]]):
    errors: List[Tuple[int, str]] = []
    scores: List[Tuple[int, MeldType, int]] = []
    for i, line in enumerate(rows):
        if not line:
            continue
        run = valider_suite(line)
        if run is not None:
            s, e = run
            scores.append((i, MeldType.SUITE, score_meld_suite(s, e)))
            continue
        grp = valider_groupe(line)
        if grp is not None:
            scores.append((i, MeldType.GROUPE, score_meld_groupe(grp, len(line))))
            continue
        errors.append((i, "Ligne invalide (ni suite, ni groupe)"))
    ok = len(errors) == 0
    return ok, errors, scores

# =====================
# Export JSON pour IA
# =====================

def export_state_json(gs: GameState, path: str = "rummikub_state.json"):
    def tile_to_dict(t: Tuile) -> Dict:
        return {
            "uid": t.uid,
            "joker": t.joker,
            "couleur": None if t.couleur is None else t.couleur.value,
            "valeur": t.valeur,
        }
    data = {
        "current_player": gs.current,
        "initial_30_done": gs.initial_30_done,
        "deck_count": len(gs.deck),
        "table": [[tile_to_dict(t) for t in row] for row in gs.table_rows],
        "hands": [[tile_to_dict(t) for t in h] for h in gs.hands],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# =====================
# Application principale
# =====================

class App:
    def __init__(self, seed: Optional[int] = 42):
        pygame.init()
        pygame.display.set_caption("Rummikub – Base Game (scrollable)")
        self.screen = pygame.display.set_mode((W, H))
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("Inter,Arial", 18)
        self.font_big = pygame.font.SysFont("Inter,Arial", 26, bold=True)
        self.font_small = pygame.font.SysFont("Inter,Arial", 14)
        self.rng = random.Random(seed)

        self.buttons = self._make_buttons()

        # Scroll state table
        self.table_scroll_y = 0
        self.dragging_scrollbar = False
        self.scroll_drag_offset = 0

        self.reset_game()

        # drag state
        self.drag_tile: Optional[TileSprite] = None
        self.drag_from: Optional[Tuple[str, int, int]] = None
        self.message = ""
        self.message_color = OK_BG

    def _make_buttons(self) -> List[Button]:
        labels = [
            ("Nouvelle Partie", "new"),
            ("Pioche", "draw"),
            ("Ajouter Ligne", "addrow"),
            ("Trier Chevalet", "sort"),
            ("Annuler Tour", "undo"),
            ("Valider Tour", "commit"),
            ("Export JSON", "export"),
        ]
        btns = []
        x = BTN_BAR.x
        for label, key in labels:
            btns.append(Button(label, x, BTN_BAR.y, 160, BTN_BAR.h, key))
            x += 170
        return btns

    # ----- modèle initial -----
    def reset_game(self):
        deck = generer_jeu_complet(self.rng.randrange(1_000_000_000))
        hands = [[], []]
        for _ in range(14):
            for j in range(2):
                hands[j].append(deck.pop())
        self.gs = GameState(deck, [], hands, 0, [False, False])
        self.rows: List[MeldRow] = []
        self.rebuild_rows_from_state()
        self.build_rack_sprites()
        self.turn_snapshot = self.snapshot()
        self.set_message(f"Joueur {self.gs.current} commence. Seuil initial 30 requis.")
        self.table_scroll_y = 0

    def snapshot(self):
        return {
            "gs": self.gs.clone(),
            "rack_count": len(self.gs.hands[self.gs.current]),
            "rows": self.serialize_rows(),
        }

    def serialize_rows(self):
        return [[ts.tile.uid for ts in row.tiles] for row in self.rows]

    def rebuild_rows_from_state(self):
        self.rows = []
        y = CONTENT_TOP_PAD
        for line in self.gs.table_rows:
            row = MeldRow(y)
            for t in line:
                row.tiles.append(TileSprite(t, 0, 0))
            row.layout()
            self.rows.append(row)
            y += ROW_HEIGHT + ROW_GAP

    # ----- RACK LAYOUT (1 ou 2 lignes auto-fit) -----
    def build_rack_sprites(self):
        self.rack: List[TileSprite] = []
        tiles = sorted(
            self.gs.hands[self.gs.current],
            key=lambda t: (t.joker, 0 if t.joker else COLORS_ORDER.index(t.couleur), 0 if t.joker else t.valeur)
        )
        self.gs.hands[self.gs.current] = tiles

        n = len(tiles)
        rows = 1 if n <= 18 else 2  # Augmenté le seuil pour passer à 2 lignes
        per_row = (n + rows - 1) // rows
        # calcul du pas horizontal pour faire tenir "per_row" tuiles dans RACK_RECT
        inner_w = RACK_RECT.w - 40  # Plus de marge
        if per_row <= 1:
            pitch = 0
        else:
            max_pitch = TILE_W + 15  # Plus d'espacement entre les tuiles
            pitch = min(max_pitch, (inner_w - TILE_W) // (per_row - 1))
        # position de départ centrée
        total_width = TILE_W + pitch * (max(0, per_row - 1))
        start_x = RACK_RECT.x + 20 + max(0, (inner_w - total_width) // 2)

        y_top = RACK_RECT.y + 35  # Plus d'espace en haut
        y_second = y_top + TILE_H + 20  # Plus d'espacement entre les lignes

        # Calculer la hauteur nécessaire pour le chevalet
        if rows == 1:
            rack_height = TILE_H + 70  # Une ligne + marges
        else:
            rack_height = TILE_H * 2 + 55  # Deux lignes + espacement + marges
        
        # Ajuster dynamiquement la zone du chevalet
        self.current_rack_rect = pygame.Rect(RACK_RECT.x, RACK_RECT.y, RACK_RECT.w, rack_height)

        for i, t in enumerate(tiles):
            rindex = 0 if i < per_row else 1
            cindex = i if i < per_row else (i - per_row)
            x = start_x + cindex * pitch
            y = y_top if rindex == 0 else y_second
            ts = TileSprite(t, x, y)
            ts.place = ("rack",)
            self.rack.append(ts)

    # ----- utils -----
    def set_message(self, msg: str, ok=True):
        self.message = msg
        self.message_color = OK_BG if ok else ERR_BG

    def find_tile_sprite(self, uid: int) -> Optional[TileSprite]:
        for ts in self.rack:
            if ts.tile.uid == uid:
                return ts
        for row in self.rows:
            for ts in row.tiles:
                if ts.tile.uid == uid:
                    return ts
        return None

    # ----- boutons -----
    def on_button(self, key: str):
        if key == "new":
            self.reset_game(); return
        if key == "sort":
            self.build_rack_sprites(); return
        if key == "addrow":
            self.add_row(); return
        if key == "undo":
            self.restore_snapshot(); self.set_message("Tour annulé."); return
        if key == "draw":
            self.draw_and_end_turn(); return
        if key == "commit":
            self.commit_turn(); return
        if key == "export":
            export_state_json(self.gs); self.set_message("État exporté vers rummikub_state.json"); return

    def add_row(self):
        # Ajoute une ligne au contenu (peut dépasser la fenêtre -> scroll)
        y = CONTENT_TOP_PAD + len(self.rows) * (ROW_HEIGHT + ROW_GAP)
        self.rows.append(MeldRow(y))

    def restore_snapshot(self):
        snap = self.turn_snapshot
        self.gs = snap["gs"].clone()
        self.rebuild_rows_from_state()
        self.build_rack_sprites()

    # ----- actions de tour -----
    def draw_and_end_turn(self):
        start_rack_count = self.turn_snapshot["rack_count"]
        if len(self.rack) < start_rack_count:
            self.set_message(
                "Vous avez déjà joué des tuiles ce tour. Validez ou Annulez avant de piocher.",
                ok=False
            )
            return
        if self.gs.deck:
            self.gs.hands[self.gs.current].append(self.gs.deck.pop())
            self.set_message(f"J{self.gs.current} pioche. Fin du tour.")
            self.end_turn()
        else:
            self.set_message("La pioche est vide.", ok=False)
        return

    def end_turn(self):
        self.gs.current = 1 - self.gs.current
        self.rebuild_rows_from_state()
        self.build_rack_sprites()
        self.turn_snapshot = self.snapshot()
        self.table_scroll_y = 0
        if not self.gs.initial_30_done[self.gs.current]:
            self.set_message(f"J{self.gs.current} joue. Seuil initial 30 requis.")
        else:
            self.set_message(f"J{self.gs.current} joue.")

    def commit_turn(self):
        self.gs.table_rows = tiles_from_rows(self.rows)
        self.gs.hands[self.gs.current] = [ts.tile for ts in self.rack]

        ok, errors, scores = validate_table_rows(self.gs.table_rows)
        if not ok:
            first = errors[0]
            self.set_message(f"Erreur ligne {first[0]+1}: {first[1]}", ok=False)
            return

        cur = self.gs.current
        start_rack_count = self.turn_snapshot["rack_count"]
        placed = start_rack_count - len(self.gs.hands[cur])

        if not self.gs.initial_30_done[cur]:
            prev_table = self.turn_snapshot["gs"].table_rows
            if prev_table:
                if len(self.gs.table_rows) < len(prev_table):
                    self.set_message("Avant 30 points, vous ne pouvez pas modifier la table existante.", ok=False)
                    return
                for i in range(len(prev_table)):
                    prev_uids = [t.uid for t in prev_table[i]]
                    now_uids = [t.uid for t in self.gs.table_rows[i]]
                    if prev_uids != now_uids:
                        self.set_message("Avant 30 points, la table ne peut pas être modifiée.", ok=False)
                        return
            new_lines = self.gs.table_rows[len(prev_table):]
            _, _, new_scores = validate_table_rows(new_lines)
            tour_points = sum(sc for (_, _, sc) in new_scores)
            if tour_points < 30:
                self.set_message("Seuil initial de 30 points non atteint.", ok=False)
                return
            self.gs.initial_30_done[cur] = True
            self.set_message(f"Seuil initial atteint ({tour_points} pts). Tour validé.")
            self.end_turn_after_commit(); return
        else:
            if placed <= 0:
                self.set_message("Vous devez poser au moins 1 tuile ou piocher.", ok=False)
                return
            self.set_message("Tour validé.")
            self.end_turn_after_commit(); return

    def end_turn_after_commit(self):
        if len(self.gs.hands[self.gs.current]) == 0:
            self.set_message(f"J{self.gs.current} a vidé son chevalet ! Victoire.")
            return
        self.end_turn()

    # ----- logique de drag & drop -----
    def pick_tile(self, pos):
        x, y = pos
        # priorité rack
        rack_rect = getattr(self, 'current_rack_rect', RACK_RECT)
        for ts in reversed(self.rack):
            if ts.rect().collidepoint(x, y):
                self.drag_tile = ts
                ts.drag = True
                ts.offx = x - ts.x
                ts.offy = y - ts.y
                self.drag_from = ("rack", -1, self.rack.index(ts))
                return
        # table (si autorisé)
        allow_table_drag = self.gs.initial_30_done[self.gs.current]
        if allow_table_drag and TABLE_RECT.collidepoint(x, y):
            content_y = y + self.table_scroll_y
            for ridx in range(len(self.rows) - 1, -1, -1):
                row = self.rows[ridx]
                row_rect = row.rect()
                if row_rect.collidepoint(x, content_y):
                    for tidx in range(len(row.tiles) - 1, -1, -1):
                        ts = row.tiles[tidx]
                        r = ts.rect()
                        if r.collidepoint(x, content_y):
                            self.drag_tile = ts
                            ts.drag = True
                            ts.offx = x - ts.x
                            ts.offy = content_y - ts.y
                            self.drag_from = ("table", ridx, tidx)
                            return

    def drop_tile(self, pos):
        if not self.drag_tile:
            return
        ts = self.drag_tile
        self.drag_tile = None
        ts.drag = False

        x, y = pos
        # déposé sur rack ?
        rack_rect = getattr(self, 'current_rack_rect', RACK_RECT)
        if rack_rect.collidepoint(x, y):
            self.remove_from_origin(ts)
            ts.place = ("rack",)
            self.rack.append(ts)
            self.build_rack_sprites()
            return
        # déposé sur table ?
        if TABLE_RECT.collidepoint(x, y):
            if not self.rows:
                self.add_row()
            content_y = y + self.table_scroll_y
            # ligne la plus proche par Y (dans l'espace contenu)
            ridx = min(range(len(self.rows)), key=lambda i: abs(self.rows[i].y - (content_y - 4)))
            row = self.rows[ridx]
            # position d'insertion par X
            insert = 0
            for i, other in enumerate(row.tiles):
                if x > other.x + other.w // 2:
                    insert = i + 1
            self.remove_from_origin(ts)
            row.tiles.insert(insert, ts)
            ts.place = ("table", ridx, insert)
            for r in self.rows:
                r.layout()
            return
        # sinon: retour à l'origine
        self.return_to_origin(ts)

    def remove_from_origin(self, ts: TileSprite):
        origin = self.drag_from
        if origin is None:
            self._remove_where_present(ts); return
        kind, ridx, tidx = origin
        if kind == "rack":
            for i, obj in enumerate(self.rack):
                if obj.tile.uid == ts.tile.uid:
                    self.rack.pop(i); break
        else:
            row = self.rows[ridx]
            for i, obj in enumerate(row.tiles):
                if obj.tile.uid == ts.tile.uid:
                    row.tiles.pop(i); break
            row.layout()

    def _remove_where_present(self, ts: TileSprite):
        for i, obj in enumerate(self.rack):
            if obj.tile.uid == ts.tile.uid:
                self.rack.pop(i); return
        for row in self.rows:
            for i, obj in enumerate(row.tiles):
                if obj.tile.uid == ts.tile.uid:
                    row.tiles.pop(i); row.layout(); return

    def return_to_origin(self, ts: TileSprite):
        kind_info = self.drag_from
        if kind_info is None:
            ts.place = ("rack",)
            self.rack.append(ts)
            self.build_rack_sprites(); return
        kind, ridx, tidx = kind_info
        if kind == "rack":
            ts.place = ("rack",)
            self.rack.append(ts)
            self.build_rack_sprites()
        else:
            row = self.rows[ridx]
            row.tiles.insert(min(tidx, len(row.tiles)), ts)
            row.layout()

    # =====================
    # Scroll helpers (table)
    # =====================
    def table_content_height(self) -> int:
        return CONTENT_TOP_PAD + max(0, len(self.rows)) * (ROW_HEIGHT + ROW_GAP)

    def clamp_scroll(self):
        content_h = self.table_content_height()
        max_scroll = max(0, content_h - TABLE_RECT.h)
        self.table_scroll_y = max(0, min(self.table_scroll_y, max_scroll))

    def scrollbar_rects(self):
        # rail et pouce (thumb)
        rail = pygame.Rect(
            TABLE_RECT.right - SCROLLBAR_W - SCROLLBAR_MARGIN,
            TABLE_RECT.y + SCROLLBAR_MARGIN,
            SCROLLBAR_W,
            TABLE_RECT.h - 2 * SCROLLBAR_MARGIN,
        )
        content_h = self.table_content_height()
        if content_h <= TABLE_RECT.h:
            thumb = None
        else:
            ratio = TABLE_RECT.h / content_h
            thumb_h = max(24, int(rail.h * ratio))
            max_scroll = content_h - TABLE_RECT.h
            y_ratio = 0 if max_scroll == 0 else self.table_scroll_y / max_scroll
            thumb_y = rail.y + int((rail.h - thumb_h) * y_ratio)
            thumb = pygame.Rect(rail.x, thumb_y, rail.w, thumb_h)
        return rail, thumb

    # =====================
    # Boucle principale
    # =====================

    def update_buttons_state(self):
        for b in self.buttons:
            b.enabled = True
        for b in self.buttons:
            if b.key == "draw":
                b.enabled = len(self.gs.deck) > 0

    def run(self):
        running = True
        while running:
            _dt = self.clock.tick(FPS) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    pos = pygame.mouse.get_pos()
                    # clics boutons
                    for b in self.buttons:
                        if b.hit(pos):
                            self.on_button(b.key)
                            break
                    else:
                        # clic dans scrollbar ?
                        rail, thumb = self.scrollbar_rects()
                        if thumb and thumb.collidepoint(pos):
                            self.dragging_scrollbar = True
                            self.scroll_drag_offset = pos[1] - thumb.y
                        else:
                            self.pick_tile(pos)
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    self.dragging_scrollbar = False
                    pos = pygame.mouse.get_pos()
                    self.drop_tile(pos)
                elif event.type == pygame.MOUSEMOTION:
                    if self.drag_tile and self.drag_tile.drag:
                        x, y = event.pos
                        # si l'on drag depuis la table, y est en espace contenu
                        if self.drag_from and self.drag_from[0] == "table":
                            self.drag_tile.x = x - self.drag_tile.offx
                            content_y = y + self.table_scroll_y
                            self.drag_tile.y = content_y - self.drag_tile.offy
                        else:
                            self.drag_tile.x = x - self.drag_tile.offx
                            self.drag_tile.y = y - self.drag_tile.offy
                    if self.dragging_scrollbar:
                        rail, thumb = self.scrollbar_rects()
                        if rail:
                            my = event.pos[1] - self.scroll_drag_offset
                            # convertir position thumb -> scroll
                            my = max(rail.y, min(my, rail.bottom - (thumb.h if thumb else 0)))
                            # ratio -> scroll_y
                            if thumb:
                                y_ratio = (my - rail.y) / (rail.h - thumb.h)
                                content_h = self.table_content_height()
                                max_scroll = max(0, content_h - TABLE_RECT.h)
                                self.table_scroll_y = int(y_ratio * max_scroll)
                                self.clamp_scroll()
                elif event.type == pygame.MOUSEWHEEL:
                    # scroll molette si sur table
                    mx, my = pygame.mouse.get_pos()
                    if TABLE_RECT.collidepoint(mx, my):
                        self.table_scroll_y -= event.y * 40  # 40 px par cran
                        self.clamp_scroll()

            self.update()
            self.draw()

        pygame.quit()

    def update(self):
        pass

    def draw(self):
        self.screen.fill(BG_COLOR)

        # Bar boutons
        draw_rounded_rect(self.screen, BTN_BAR, (52, 64, 92), 12)
        for b in self.buttons:
            b.draw(self.screen, self.font)

        # Table background
        draw_rounded_rect(self.screen, TABLE_RECT, TABLE_BG, 12)

        # Dessin des lignes/tuiles dans TABLE_RECT avec clipping
        table_surface = self.screen.subsurface(TABLE_RECT)
        table_surface.fill(TABLE_BG)

        # Dessiner les lignes visibles (test rapide via y)
        for row in self.rows:
            if (row.y - self.table_scroll_y) > (TABLE_RECT.h + ROW_HEIGHT):
                continue
            if (row.y - self.table_scroll_y + ROW_HEIGHT) < -ROW_HEIGHT:
                continue
            row.draw(table_surface, offset_y=self.table_scroll_y)
            for ts in row.tiles:
                if ts is not self.drag_tile:
                    ts.draw(table_surface, self.font_big, offset_y=self.table_scroll_y)

        # Afficher la tuile drag en top (si depuis table -> utiliser subsurface)
        if self.drag_tile is not None:
            if self.drag_from and self.drag_from[0] == "table":
                self.drag_tile.draw(table_surface, self.font_big, offset_y=self.table_scroll_y)
            else:
                self.drag_tile.draw(self.screen, self.font_big, offset_y=0)

        # Scrollbar
        rail, thumb = self.scrollbar_rects()
        if self.table_content_height() > TABLE_RECT.h:
            pygame.draw.rect(self.screen, (210, 214, 222), rail, border_radius=6)
            if thumb:
                pygame.draw.rect(self.screen, (120, 130, 150), thumb, border_radius=6)

        # Chevalet
        rack_rect = getattr(self, 'current_rack_rect', RACK_RECT)
        draw_rounded_rect(self.screen, rack_rect, RACK_BG, 12)
        cur = self.gs.current
        info1 = self.font.render(f"Joueur {cur} (chevalet : {len(self.gs.hands[cur])})", True, (30, 30, 40))
        info2 = self.font.render(f"Adversaire : {len(self.gs.hands[1-cur])} tuiles", True, (80, 80, 95))
        info3 = self.font.render(f"Pioche : {len(self.gs.deck)} tuiles", True, (60, 100, 140))
        self.screen.blit(info1, (rack_rect.x + 10, rack_rect.y + 6))
        self.screen.blit(info2, (rack_rect.right - 260, rack_rect.y + 6))
        self.screen.blit(info3, (rack_rect.x + 10, rack_rect.y + 25))

        for ts in self.rack:
            if ts is not self.drag_tile:
                ts.draw(self.screen, self.font_big)

        # Message
        msg_rect = MSG_RECT
        draw_rounded_rect(self.screen, msg_rect, self.message_color, 8)
        txt = self.font.render(self.message, True, (255, 255, 255))
        self.screen.blit(txt, (msg_rect.x + 10, msg_rect.y + 4))

        # Conseils
        hint = "Molette sur la table pour défiler. Avant 30 : posez depuis le chevalet. Après 30 : réarrangez la table."
        hint_surf = self.font_small.render(hint, True, (90, 95, 110))
        self.screen.blit(hint_surf, (TABLE_RECT.x + 8, TABLE_RECT.bottom - 20))

        pygame.display.flip()

# =====================
# Lancement
# =====================

if __name__ == "__main__":
    App().run()
