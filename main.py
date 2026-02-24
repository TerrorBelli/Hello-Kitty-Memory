from enum import Enum
import random
from dataclasses import dataclass
from pathlib import Path

from kivy.config import Config
Config.set('graphics', 'width', '1280')
Config.set('graphics', 'height', '720')
Config.set('graphics', 'resizable', False)

from kivy.animation import Animation
from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.graphics.texture import Texture
from kivy.properties import NumericProperty
from kivy.uix.button import Button
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

Window.clearcolor = (1, 0.85, 0.9, 1)


class GameState(str, Enum):
    Player1Play = 'Player1Play'
    Player2Play = 'Player2Play'
    Player1Win = 'Player1Win'
    Player2Win = 'Player2Win'


@dataclass
class Card:
    value: int
    face_texture: Texture
    flipped: bool = False
    removed: bool = False

    def get_display_texture(self, back_texture: Texture) -> Texture:
        if self.flipped:
            return self.face_texture
        return back_texture


class Game:
    def __init__(self):
        self.assets_dir = Path(__file__).parent / 'assets'
        self.state = GameState.Player1Play
        self.player1_score = 0
        self.player2_score = 0
        self.back_texture = self._load_texture(self.assets_dir / 'back.png')
        self.cards = self._create_cards()
        self.selected_indices: list[int] = []

    def _load_texture(self, image_path: Path) -> Texture:
        if not image_path.exists():
            raise FileNotFoundError(f'Image introuvable: {image_path}')
        return CoreImage(str(image_path)).texture

    def _create_cards(self) -> list[Card]:
        cards: list[Card] = []
        for value in range(1, 16):
            face_texture = self._load_texture(self.assets_dir / f'{value}.png')
            cards.append(Card(value=value, face_texture=face_texture))
            cards.append(Card(value=value, face_texture=face_texture))

        random.shuffle(cards)
        return cards

    def get_card_texture(self, index: int) -> Texture:
        card = self.cards[index]
        return card.get_display_texture(self.back_texture)

    def current_player(self) -> int:
        if self.state == GameState.Player1Play:
            return 1
        return 2

    def can_flip(self, index: int) -> bool:
        if len(self.selected_indices) >= 2:
            return False
        card = self.cards[index]
        return (not card.removed) and (not card.flipped)

    def flip_card(self, index: int):
        self.cards[index].flipped = True
        self.selected_indices.append(index)

    def evaluate_pair(self) -> str | None:
        if len(self.selected_indices) < 2:
            return None

        first_idx, second_idx = self.selected_indices
        first_card = self.cards[first_idx]
        second_card = self.cards[second_idx]

        if first_card.value == second_card.value:
            first_card.removed = True
            second_card.removed = True
            if self.state == GameState.Player1Play:
                self.player1_score += 1
            else:
                self.player2_score += 1
            self.selected_indices.clear()
            self._update_win_state_if_finished()
            return 'match'

        return 'mismatch'

    def resolve_mismatch(self):
        for index in self.selected_indices:
            self.cards[index].flipped = False
        self.selected_indices.clear()

        if self.state == GameState.Player1Play:
            self.state = GameState.Player2Play
        elif self.state == GameState.Player2Play:
            self.state = GameState.Player1Play

    def _update_win_state_if_finished(self):
        if any(not card.removed for card in self.cards):
            return

        if self.player1_score >= self.player2_score:
            self.state = GameState.Player1Win
        else:
            self.state = GameState.Player2Win


class CardWidget(Widget):
    flip_progress = NumericProperty(1.0)

    def __init__(self, card_index: int, texture: Texture, on_press, **kwargs):
        super().__init__(**kwargs)
        self.card_index = card_index
        self._on_press = on_press
        with self.canvas:
            self.rectangle = RoundedRectangle(texture=texture, radius=[14])
        self.bind(pos=self._update_graphics, size=self._update_graphics, flip_progress=self._update_graphics)

    def _update_graphics(self, *_):
        draw_width = max(self.width * self.flip_progress, 1)
        draw_x = self.center_x - draw_width / 2
        self.rectangle.pos = (draw_x, self.y)
        self.rectangle.size = (draw_width, self.height)

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        self._on_press(self.card_index)
        return True

    def animate_flip_to_texture(self, target_texture: Texture, on_complete=None):
        def apply_texture(*_):
            self.rectangle.texture = target_texture

        shrink = Animation(flip_progress=0.0, duration=0.12)
        expand = Animation(flip_progress=1.0, duration=0.12)

        shrink.bind(on_complete=apply_texture)
        if on_complete is not None:
            expand.bind(on_complete=lambda *_: on_complete())
        (shrink + expand).start(self)

    def remove_from_board(self):
        self.disabled = True
        Animation(opacity=0.0, duration=0.18).start(self)


class CardGrid(FloatLayout):
    rows = 6
    cols = 5
    grid_padding = 14
    card_spacing = 8

    def __init__(self, game: Game, on_state_changed, **kwargs):
        super().__init__(**kwargs)
        self.game = game
        self.on_state_changed = on_state_changed
        self.is_locked = False
        self.card_widgets: list[CardWidget] = []

        for index in range(len(self.game.cards)):
            texture = self.game.get_card_texture(index)
            card_widget = CardWidget(
                card_index=index,
                texture=texture,
                on_press=self._on_card_pressed,
                size_hint=(None, None),
            )
            self.card_widgets.append(card_widget)
            self.add_widget(card_widget)

        self.bind(size=self._layout_cards, pos=self._layout_cards)
        self._layout_cards()

    def _layout_cards(self, *_):
        available_width = self.width - 2 * self.grid_padding - (self.cols - 1) * self.card_spacing
        available_height = self.height - 2 * self.grid_padding - (self.rows - 1) * self.card_spacing

        if available_width <= 0 or available_height <= 0:
            return

        card_size = min(available_width / self.cols, available_height / self.rows)
        grid_width = self.cols * card_size + (self.cols - 1) * self.card_spacing
        grid_height = self.rows * card_size + (self.rows - 1) * self.card_spacing

        start_x = self.x + (self.width - grid_width) / 2
        start_y = self.y + (self.height - grid_height) / 2

        for index, card_widget in enumerate(self.card_widgets):
            row = index // self.cols
            col = index % self.cols
            x = start_x + col * (card_size + self.card_spacing)
            y = start_y + (self.rows - 1 - row) * (card_size + self.card_spacing)
            card_widget.pos = (x, y)
            card_widget.size = (card_size, card_size)

    def _on_card_pressed(self, card_index: int):
        if self.is_locked or not self.game.can_flip(card_index):
            return

        self.is_locked = True
        self.game.flip_card(card_index)

        texture = self.game.get_card_texture(card_index)
        card_widget = self.card_widgets[card_index]

        def after_reveal():
            self._after_card_revealed()

        card_widget.animate_flip_to_texture(texture, on_complete=after_reveal)

    def _after_card_revealed(self):
        if len(self.game.selected_indices) < 2:
            self.is_locked = False
            self.on_state_changed()
            return

        result = self.game.evaluate_pair()
        self.on_state_changed()

        if result == 'match':
            removed_indices = [
                index for index, card in enumerate(self.game.cards) if card.removed and not self.card_widgets[index].disabled
            ]
            for index in removed_indices:
                self.card_widgets[index].remove_from_board()
            self.is_locked = False
            return

        def hide_pair(*_):
            indices = list(self.game.selected_indices)
            self.game.resolve_mismatch()

            pending = {'count': len(indices)}

            def on_card_hidden():
                pending['count'] -= 1
                if pending['count'] == 0:
                    self.is_locked = False
                    self.on_state_changed()

            for index in indices:
                back_texture = self.game.get_card_texture(index)
                self.card_widgets[index].animate_flip_to_texture(back_texture, on_complete=on_card_hidden)

        Clock.schedule_once(hide_pair, 0.55)


class RoundedPanel(FloatLayout):
    def __init__(self, bg_color=(1, 1, 1, 0.82), radius=18, **kwargs):
        super().__init__(**kwargs)
        self._bg_color = bg_color
        self._radius = radius
        with self.canvas.before:
            self._panel_color = Color(*self._bg_color)
            self._panel_rect = RoundedRectangle(radius=[self._radius])
        self.bind(pos=self._update_background, size=self._update_background)

    def _update_background(self, *_):
        self._panel_rect.pos = self.pos
        self._panel_rect.size = self.size


class RoundedBoxLayout(BoxLayout):
    def __init__(self, bg_color=(1, 1, 1, 0.82), radius=18, **kwargs):
        super().__init__(**kwargs)
        self._bg_color = bg_color
        self._radius = radius
        with self.canvas.before:
            self._panel_color = Color(*self._bg_color)
            self._panel_rect = RoundedRectangle(radius=[self._radius])
        self.bind(pos=self._update_background, size=self._update_background)

    def _update_background(self, *_):
        self._panel_rect.pos = self.pos
        self._panel_rect.size = self.size


class GameView(BoxLayout):
    def __init__(self, game: Game, **kwargs):
        super().__init__(orientation='horizontal', spacing=12, padding=12, **kwargs)
        self.game = game
        self._winner_anim_running = False
        self._status_default_color = (0.20, 0.08, 0.20, 1)
        self._status_win_color = (0.86, 0.34, 0.55, 1)
        self._status_default_font_size = 20
        self._status_pulse_font_size = 24

        self.board_panel = FloatLayout(size_hint=(2, 1))
        self.grid = CardGrid(game=self.game, on_state_changed=self._refresh_scoreboard)
        self.board_panel.add_widget(self.grid)
        self.add_widget(self.board_panel)

        self.score_panel = RoundedBoxLayout(
            orientation='vertical',
            size_hint=(1, 1),
            spacing=10,
            padding=[14, 14, 14, 14],
            bg_color=(1, 1, 1, 0.78),
        )

        self.title_label = Label(
            text='SCORES',
            size_hint=(1, 0.12),
            halign='center',
            valign='middle',
            color=(0.26, 0.12, 0.26, 1),
            bold=True,
        )

        self.player1_label = Label(
            text='',
            size_hint=(1, 0.12),
            halign='left',
            valign='middle',
            color=(0.30, 0.13, 0.30, 1),
            bold=True,
        )

        self.player2_label = Label(
            text='',
            size_hint=(1, 0.12),
            halign='left',
            valign='middle',
            color=(0.30, 0.13, 0.30, 1),
            bold=True,
        )

        self.status_label = Label(
            text='',
            size_hint=(1, 0.18),
            halign='left',
            valign='middle',
            color=self._status_default_color,
            font_size=self._status_default_font_size,
            bold=True,
        )

        self.spacer = Widget(size_hint=(1, 0.34))

        self.new_game_button = Button(
            text='Nouvelle partie',
            size_hint=(1, 0.12),
            background_normal='',
            background_color=(0.97, 0.66, 0.82, 1),
            color=(0.25, 0.1, 0.2, 1),
            bold=True,
        )
        self.new_game_button.bind(on_release=self._on_new_game)

        self.score_panel.add_widget(self.title_label)
        self.score_panel.add_widget(self.player1_label)
        self.score_panel.add_widget(self.player2_label)
        self.score_panel.add_widget(self.status_label)
        self.score_panel.add_widget(self.spacer)
        self.score_panel.add_widget(self.new_game_button)

        for label in (self.title_label, self.player1_label, self.player2_label, self.status_label):
            label.bind(size=self._update_label_text_size)

        self.score_panel.bind(size=self._update_typography)
        self.add_widget(self.score_panel)
        self._refresh_scoreboard()

    def _update_label_text_size(self, *_):
        self.title_label.text_size = self.title_label.size
        self.player1_label.text_size = self.player1_label.size
        self.player2_label.text_size = self.player2_label.size
        self.status_label.text_size = self.status_label.size

    def _update_typography(self, *_):
        panel_width = self.score_panel.width
        base_font = max(15, min(27, panel_width * 0.06))
        self.title_label.font_size = base_font + 2
        self.player1_label.font_size = base_font
        self.player2_label.font_size = base_font
        self.new_game_button.font_size = base_font

        self._status_default_font_size = max(16, min(30, panel_width * 0.065))
        self._status_pulse_font_size = self._status_default_font_size + 4
        if not self._winner_anim_running:
            self.status_label.font_size = self._status_default_font_size

    def _on_new_game(self, *_):
        self._stop_winner_pulse()
        self.board_panel.remove_widget(self.grid)
        self.game = Game()
        self.grid = CardGrid(game=self.game, on_state_changed=self._refresh_scoreboard)
        self.board_panel.add_widget(self.grid)
        self._refresh_scoreboard()

    def _refresh_scoreboard(self):
      

        self.player1_label.text = f'Joueur 1 : {self.game.player1_score} point(s)'
        self.player2_label.text = f'Joueur 2 : {self.game.player2_score} point(s)'

        if self.game.state == GameState.Player1Play:
            self.status_label.text = 'Tour en cours : Joueur 1'
            self._stop_winner_pulse()
        elif self.game.state == GameState.Player2Play:
            self.status_label.text = 'Tour en cours : Joueur 2'
            self._stop_winner_pulse()
        elif self.game.state == GameState.Player1Win:
            self.status_label.text = 'Gagnant : Joueur 1'
            self._start_winner_pulse()
        else:
            self.status_label.text = 'Gagnant : Joueur 2'
            self._start_winner_pulse()

    def _start_winner_pulse(self):
        if self._winner_anim_running:
            return

        self._winner_anim_running = True

        def loop_animation(*_):
            if not self._winner_anim_running:
                return

            grow = Animation(
                font_size=self._status_pulse_font_size,
                color=self._status_win_color,
                duration=0.32,
            )
            shrink = Animation(
                font_size=self._status_default_font_size,
                color=self._status_default_color,
                duration=0.32,
            )
            pulse = grow + shrink
            pulse.bind(on_complete=loop_animation)
            pulse.start(self.status_label)

        loop_animation()

    def _stop_winner_pulse(self):
        self._winner_anim_running = False
        Animation.cancel_all(self.status_label)
        self.status_label.font_size = self._status_default_font_size
        self.status_label.color = self._status_default_color


class HelloKittyMemoryApp(App):
    def build(self):
        self.game = Game()
        self.title = 'Hello Kitty Memory'
        self.icon = 'hello.png'
        return GameView(game=self.game)


HelloKittyMemoryApp().run()