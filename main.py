#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Rummikub – Base Game (2 joueurs en alternance, sans IA) avec interface Pygame.

Objectifs :
- Jouer en hotseat (2 humains) avec drag & drop des tuiles.
- Règles principales : suites & groupes (avec jokers), seuil initial 30 (mélange
  uniquement à partir de sa main jusqu'à validation des 30), pioche qui termine
  le tour, victoire quand un joueur vide son chevalet.
- Manipulation complète de la table APRES validation des 30 points initiaux.
- Export JSON de l'état pour usage futur par des IA (menu Export JSON).

Dépendances :
    pip install pygame

Lancer :
    python rummikub_gui.py

Contrôles :
- Glisser-déposer tuiles entre chevalet et table (et entre lignes de la table).
- Boutons :
  [Nouvelle Partie] [Pioche] [Ajouter Ligne] [Trier Chevalet] [Annuler Tour]
  [Valider Tour] [Export JSON]

Notes :
- Avant d'avoir validé les 30 points initiaux, le joueur ne peut pas manipuler
  les tuiles déjà sur la table. Il ne peut poser que des nouvelles combinaisons
  issues de son chevalet.
- Après les 30 points, on peut librement réarranger toute la table, mais le
  tour n'est valide que si au moins 1 tuile du chevalet a été posée.
- La validation échoue si la table contient une ligne invalide ; un message est
  affiché et on peut corriger ou [Annuler Tour].
- L'outil "Export JSON" écrit un snapshot de l'état courant dans
  ./rummikub_state.json pour être exploité plus tard (IA, analyses, etc.).
"""
from __future__ import annotations

import json
import math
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
    """Valide une suite (même couleur, valeurs consécutives, ≥3) avec jokers.
    Retourne (start, end) si valide, sinon None.
    Règles : pas de doublon de valeur réelle, et au moins 1 non-joker.
    """
    if len(tuiles) < 3:
        return None
    non_j = [t for t in tuiles if not t.joker]
    if not non_j:
        return None
    couleurs = {t.couleur for t in non_j}
    if len(couleurs) != 1:
        return None
    valeurs = sorted(t.valeur for t in non_j)  # type: ignore
    # Interdit deux mêmes valeurs réelles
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
    """Valide un groupe (même valeur, 3–4 tuiles, couleurs distinctes) avec jokers.
    Retourne la valeur du groupe si valide, sinon None.
    """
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

TILE_W, TILE_H = 64, 88
TILE_RADIUS = 10
TILE_BORDER = (60, 60, 60)
TILE_FILL = (250, 250, 250)

COLOR_MAP = {
    Couleur.ROUGE: (200, 50, 50),
    Couleur.BLEU: (50, 100, 210),
    Couleur.NOIR: (30, 30, 30),
    Couleur.ORANGE: (220, 130, 10),
}

# Zones
TABLE_RECT = pygame.Rect(40, 80, W - 80, 480)
RACK_RECT = pygame.Rect(40, H - 180, W - 80, 140)
BTN_BAR = pygame.Rect(40, 20, W - 80, 44)
MSG_RECT = pygame.Rect(40, TABLE_RECT.bottom + 8, W - 80, 32)

ROW_HEIGHT = TILE_H + 12
ROW_GAP = 10
ROW_START_Y = TABLE_RECT.y + 10
ROW_LEFT_X = TABLE_RECT.x + 12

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
        self.x = x
        self.y = y
        self.w = TILE_W
        self.h = TILE_H
        self.drag = False
        self.offx = 0
        self.offy = 0
        # localisation : 'rack' ou ('table', row_index, pos_index)
        self.place = ("rack",)

    def rect(self) -> pygame.Rect:
        return pygame.Rect(int(self.x), int(self.y), self.w, self.h)

    def draw(self, screen, font_big):
        r = self.rect()
        # base
        draw_rounded_rect(screen, r, TILE_FILL, TILE_RADIUS)
        pygame.draw.rect(screen, TILE_BORDER, r, width=2, border_radius=TILE_RADIUS)
        # numéro / J
        if self.tile.joker:
            text = font_big.render("J", True, (120, 40, 140))
        else:
            color = COLOR_MAP[self.tile.couleur]
            text = font_big.render(str(self.tile.valeur), True, color)
        screen.blit(text, text.get_rect(center=r.center))

class MeldRow:
    def __init__(self, y: int):
        self.y = y
        self.tiles: List[TileSprite] = []  # ordre gauche->droite

    def rect(self) -> pygame.Rect:
        return pygame.Rect(ROW_LEFT_X - 6, self.y - 6, TABLE_RECT.w - 24, ROW_HEIGHT)

    def layout(self):
        # positionner les tuiles en colonnes espacées
        x = ROW_LEFT_X
        for ts in self.tiles:
            ts.x = x
            ts.y = self.y
            x += TILE_W + 8

    def draw(self, screen):
        # zone de ligne discrète
        r = self.rect()
        pygame.draw.rect(screen, (245, 246, 250), r, border_radius=6)
        pygame.draw.rect(screen, (210, 214, 222), r, width=1, border_radius=6)

# =====================
# Etat logique du jeu
# =====================

@dataclass
class GameState:
    deck: List[Tuile]
    table_rows: List[List[Tuile]]  # liste de lignes, chaque ligne = liste de tuiles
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

def validate_table_rows(rows: List[List[Tuile]]) -> Tuple[bool, List[Tuple[int, str]], List[Tuple[int, MeldType, int]]]:
    """Retourne (ok, erreurs, scores)
    - erreurs : liste (row_index, message)
    - scores : liste (row_index, type, score)
    """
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
        pygame.display.set_caption("Rummikub – Base Game (sans IA)")
        self.screen = pygame.display.set_mode((W, H))
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("Inter,Arial", 18)
        self.font_big = pygame.font.SysFont("Inter,Arial", 28, bold=True)
        self.font_small = pygame.font.SysFont("Inter,Arial", 14)
        self.rng = random.Random(seed)

        self.buttons = self._make_buttons()

        self.reset_game()

        # drag state
        self.drag_tile: Optional[TileSprite] = None
        self.drag_from: Optional[Tuple[str, int, int]] = None  # ("rack"|"table", row_index, pos_index)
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
        # UI rows & rack sprites (seulement joueur courant visible)
        self.rows: List[MeldRow] = []
        self.rebuild_rows_from_state()
        self.build_rack_sprites()
        self.turn_snapshot = self.snapshot()
        self.set_message(f"Joueur {self.gs.current} commence. Seuil initial 30 requis.")

    def snapshot(self):
        return {
            "gs": self.gs.clone(),
            "rack_count": len(self.gs.hands[self.gs.current]),
            "rows": self.serialize_rows(),
        }

    def serialize_rows(self):
        return [[ts.tile.uid for ts in row.tiles] for row in self.rows]

    def rebuild_rows_from_state(self):
        # Reconstruire des MeldRow à partir de gs.table_rows
        self.rows = []
        y = ROW_START_Y
        for line in self.gs.table_rows:
            row = MeldRow(y)
            for t in line:
                row.tiles.append(TileSprite(t, 0, 0))
            row.layout()
            self.rows.append(row)
            y += ROW_HEIGHT + ROW_GAP

    def build_rack_sprites(self):
        # Construire les sprites du chevalet du joueur courant
        self.rack: List[TileSprite] = []
        x = RACK_RECT.x + 10
        y = RACK_RECT.y + 24
        # ordre visuel tri par couleur puis valeur
        tiles = sorted(self.gs.hands[self.gs.current], key=lambda t: (t.joker, 0 if t.joker else COLORS_ORDER.index(t.couleur), 0 if t.joker else t.valeur))  # type: ignore
        self.gs.hands[self.gs.current] = tiles
        for t in tiles:
            ts = TileSprite(t, x, y)
            ts.place = ("rack",)
            self.rack.append(ts)
            x += TILE_W + 8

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
            self.reset_game()
            return
        if key == "sort":
            self.build_rack_sprites()
            return
        if key == "addrow":
            self.add_row()
            return
        if key == "undo":
            self.restore_snapshot()
            self.set_message("Tour annulé.")
            return
        if key == "draw":
            self.draw_and_end_turn()
            return
        if key == "commit":
            self.commit_turn()
            return
        if key == "export":
            export_state_json(self.gs)
            self.set_message("État exporté vers rummikub_state.json")
            return

    def add_row(self):
        # ajouter une ligne visuelle à la fin
        y = ROW_START_Y + len(self.rows) * (ROW_HEIGHT + ROW_GAP)
        if y + ROW_HEIGHT > TABLE_RECT.bottom - 10:
            self.set_message("Plus d'espace pour de nouvelles lignes.", ok=False)
            return
        self.rows.append(MeldRow(y))

    def restore_snapshot(self):
        snap = self.turn_snapshot
        self.gs = snap["gs"].clone()
        self.rebuild_rows_from_state()
        self.build_rack_sprites()

    # ----- actions de tour -----
    def draw_and_end_turn(self):
    
        # A-t-on déjà joué des tuiles depuis le chevalet ce tour ?
        start_rack_count = self.turn_snapshot["rack_count"]
        if len(self.rack) < start_rack_count:
            self.set_message(
                "Vous avez déjà joué des tuiles ce tour. Validez ou Annulez avant de piocher.",
                ok=False
            )
            return

        # OK pour piocher uniquement si aucune tuile n'a été jouée ce tour
        if self.gs.deck:
            self.gs.hands[self.gs.current].append(self.gs.deck.pop())
            self.set_message(f"J{self.gs.current} pioche. Fin du tour.")
            self.end_turn()
        else:
            self.set_message("La pioche est vide.", ok=False)
        return


    def end_turn(self):
        # Prochain joueur
        self.gs.current = 1 - self.gs.current
        # Rebuild viewpoints
        self.rebuild_rows_from_state()
        self.build_rack_sprites()
        self.turn_snapshot = self.snapshot()
        if not self.gs.initial_30_done[self.gs.current]:
            self.set_message(f"J{self.gs.current} joue. Seuil initial 30 requis.")
        else:
            self.set_message(f"J{self.gs.current} joue.")

    def commit_turn(self):
        # Synchroniser rows (UI) -> gs.table_rows
        self.gs.table_rows = tiles_from_rows(self.rows)

        # Synchroniser le chevalet (UI) -> main du joueur courant (enlève les tuiles posées)
        self.gs.hands[self.gs.current] = [ts.tile for ts in self.rack]

        # Validation des lignes
        ok, errors, scores = validate_table_rows(self.gs.table_rows)
        if not ok:
            first = errors[0]
            self.set_message(f"Erreur ligne {first[0]+1}: {first[1]}", ok=False)
            return

        # Règles selon l'état initial_30
        cur = self.gs.current
        start_rack_count = self.turn_snapshot["rack_count"]
        placed = start_rack_count - len(self.gs.hands[cur])  # nb tuiles sorties du rack

        if not self.gs.initial_30_done[cur]:
            # Interdiction de manipuler les tuiles déjà sur la table avant seuil 30 :
            # On vérifie que la table précédente + nouvelles lignes = table actuelle (sans toucher aux anciennes lignes)
            prev_table = self.turn_snapshot["gs"].table_rows
            # si la table précédente n'était pas vide, on refuse toute modification
            if prev_table:
                # on autorise seulement à ajouter des lignes nouvelles SANS toucher aux anciennes
                if len(self.gs.table_rows) < len(prev_table):
                    self.set_message("Avant 30 points, vous ne pouvez pas modifier la table existante.", ok=False)
                    return
                # vérifier que les premières lignes sont identiques (par uid)
                for i in range(len(prev_table)):
                    prev_uids = [t.uid for t in prev_table[i]]
                    now_uids = [t.uid for t in self.gs.table_rows[i]]
                    if prev_uids != now_uids:
                        self.set_message("Avant 30 points, la table ne peut pas être modifiée.", ok=False)
                        return
            # Calcul du score posé CE TOUR (somme des nouvelles lignes uniquement)
            new_lines = self.gs.table_rows[len(prev_table):]
            _, _, new_scores = validate_table_rows(new_lines)
            tour_points = sum(sc for (_, _, sc) in new_scores)
            if tour_points < 30:
                self.set_message("Seuil initial de 30 points non atteint.", ok=False)
                return
            self.gs.initial_30_done[cur] = True
            self.set_message(f"Seuil initial atteint ({tour_points} pts). Tour validé.")
            self.end_turn_after_commit()
            return
        else:
            # Après 30 : table libre mais il faut au moins 1 tuile posée depuis le rack
            if placed <= 0:
                self.set_message("Vous devez poser au moins 1 tuile ou piocher.", ok=False)
                return
            # Table déjà validée plus haut
            self.set_message("Tour validé.")
            self.end_turn_after_commit()
            return

    def end_turn_after_commit(self):
        # Victoire ?
        if len(self.gs.hands[self.gs.current]) == 0:
            self.set_message(f"J{self.gs.current} a vidé son chevalet ! Victoire.")
            # On n'enchaîne pas automatiquement un nouveau tour.
            return
        self.end_turn()

    # ----- logique de drag & drop -----
    def pick_tile(self, pos):
        x, y = pos
        # priorité aux tuiles de rack (plus accessibles)
        for ts in reversed(self.rack):
            if ts.rect().collidepoint(x, y):
                self.drag_tile = ts
                ts.drag = True
                ts.offx = x - ts.x
                ts.offy = y - ts.y
                self.drag_from = ("rack", -1, self.rack.index(ts))
                return
        # table : on peut prendre des tuiles selon règles
        allow_table_drag = self.gs.initial_30_done[self.gs.current]
        if allow_table_drag:
            for ridx in range(len(self.rows) - 1, -1, -1):
                row = self.rows[ridx]
                for tidx in range(len(row.tiles) - 1, -1, -1):
                    ts = row.tiles[tidx]
                    if ts.rect().collidepoint(x, y):
                        self.drag_tile = ts
                        ts.drag = True
                        ts.offx = x - ts.x
                        ts.offy = y - ts.y
                        self.drag_from = ("table", ridx, tidx)
                        return

    def drop_tile(self, pos):
        if not self.drag_tile:
            return
        ts = self.drag_tile
        self.drag_tile = None
        ts.drag = False

        x, y = pos
        # Si déposé sur le rack
        if RACK_RECT.collidepoint(x, y):
            # supprimer de l'endroit d'origine
            self.remove_from_origin(ts)
            # insérer en fin du rack
            ts.place = ("rack",)
            self.rack.append(ts)
            # relayer rack
            self.build_rack_sprites()
            return
        # Si déposé dans la zone table : choisir la ligne la plus proche ou créer ligne si vide
        if TABLE_RECT.collidepoint(x, y):
            # indice de ligne la plus proche en Y
            if not self.rows:
                self.add_row()
            ridx = min(range(len(self.rows)), key=lambda i: abs(self.rows[i].y - y))
            row = self.rows[ridx]
            # position d'insertion approx par X
            insert = 0
            for i, other in enumerate(row.tiles):
                if x > other.x + other.w // 2:
                    insert = i + 1
            # retirer de l'origine, puis insérer
            self.remove_from_origin(ts)
            row.tiles.insert(insert, ts)
            ts.place = ("table", ridx, insert)
            # relayout lignes
            for r in self.rows:
                r.layout()
            return
        # Sinon : remettre à l'origine
        self.return_to_origin(ts)

    def remove_from_origin(self, ts: TileSprite):
        origin = self.drag_from
        if origin is None:
            # on tente de retirer de sa place actuelle
            self._remove_where_present(ts)
            return
        kind, ridx, tidx = origin
        if kind == "rack":
            # enlever l'objet correspondant dans rack
            for i, obj in enumerate(self.rack):
                if obj.tile.uid == ts.tile.uid:
                    self.rack.pop(i)
                    break
        else:
            row = self.rows[ridx]
            # prudence si indices ont changé, rechercher par uid
            for i, obj in enumerate(row.tiles):
                if obj.tile.uid == ts.tile.uid:
                    row.tiles.pop(i)
                    break
            row.layout()

    def _remove_where_present(self, ts: TileSprite):
        # utilitaire de secours
        for i, obj in enumerate(self.rack):
            if obj.tile.uid == ts.tile.uid:
                self.rack.pop(i)
                return
        for row in self.rows:
            for i, obj in enumerate(row.tiles):
                if obj.tile.uid == ts.tile.uid:
                    row.tiles.pop(i)
                    row.layout()
                    return

    def return_to_origin(self, ts: TileSprite):
        # remettre visuellement l'objet à sa place logique
        kind_info = self.drag_from
        if kind_info is None:
            # replacer au rack et relayer
            ts.place = ("rack",)
            self.rack.append(ts)
            self.build_rack_sprites()
            return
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
    # Boucle principale
    # =====================

    def update_buttons_state(self):
        # Activer/désactiver selon contexte
        for b in self.buttons:
            b.enabled = True
        # Pioche non dispo si deck vide
        for b in self.buttons:
            if b.key == "draw":
                b.enabled = len(self.gs.deck) > 0
        # Valider : toujours possible (c'est la validation qui dira si ok)
        # Annuler Tour : possible si modifications présentes
        # (on laisse toujours possible)

    def run(self):
        running = True
        while running:
            dt = self.clock.tick(FPS) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    pos = pygame.mouse.get_pos()
                    # boutons
                    for b in self.buttons:
                        if b.hit(pos):
                            self.on_button(b.key)
                            break
                    else:
                        self.pick_tile(pos)
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    pos = pygame.mouse.get_pos()
                    self.drop_tile(pos)
                elif event.type == pygame.MOUSEMOTION:
                    if self.drag_tile and self.drag_tile.drag:
                        x, y = event.pos
                        self.drag_tile.x = x - self.drag_tile.offx
                        self.drag_tile.y = y - self.drag_tile.offy

            self.update()
            self.draw()

        pygame.quit()

    def update(self):
        # rien de spécial pour l'instant
        pass

    def draw(self):
        self.screen.fill(BG_COLOR)

        # Bar boutons
        draw_rounded_rect(self.screen, BTN_BAR, (52, 64, 92), 12)
        for b in self.buttons:
            b.draw(self.screen, self.font)

        # Table
        draw_rounded_rect(self.screen, TABLE_RECT, TABLE_BG, 12)
        # lignes
        for row in self.rows:
            row.draw(self.screen)
            for ts in row.tiles:
                if ts is not self.drag_tile:
                    ts.draw(self.screen, self.font_big)
        # Chevalet courant
        draw_rounded_rect(self.screen, RACK_RECT, RACK_BG, 12)
        # infos joueurs
        cur = self.gs.current
        info1 = self.font.render(f"Joueur {cur} (chevalet : {len(self.gs.hands[cur])})", True, (30, 30, 40))
        info2 = self.font.render(f"Adversaire : {len(self.gs.hands[1-cur])} tuiles", True, (80, 80, 95))
        self.screen.blit(info1, (RACK_RECT.x + 10, RACK_RECT.y + 6))
        self.screen.blit(info2, (RACK_RECT.right - 260, RACK_RECT.y + 6))

        for ts in self.rack:
            if ts is not self.drag_tile:
                ts.draw(self.screen, self.font_big)

        # Drag tile on top
        if self.drag_tile is not None:
            self.drag_tile.draw(self.screen, self.font_big)

        # Message
        msg_rect = MSG_RECT
        draw_rounded_rect(self.screen, msg_rect, self.message_color, 8)
        txt = self.font.render(self.message, True, (255, 255, 255))
        self.screen.blit(txt, (msg_rect.x + 10, msg_rect.y + 6))

        # Conseils contextuels
        hint = "Avant 30 : posez des lignes depuis le chevalet. Après 30 : vous pouvez réarranger la table."
        hint_surf = self.font_small.render(hint, True, (90, 95, 110))
        self.screen.blit(hint_surf, (TABLE_RECT.x + 8, TABLE_RECT.bottom - 20))

        pygame.display.flip()

# =====================
# Lancement
# =====================

if __name__ == "__main__":
    App().run()
