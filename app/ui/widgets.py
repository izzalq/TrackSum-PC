from kivy.animation import Animation
from kivy.metrics import dp
from kivy.properties import ListProperty, NumericProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.graphics import Color, Line, RoundedRectangle

from .theme import PALETTE


class Surface(BoxLayout):
    background_color = ListProperty(PALETTE["surface"])
    border_color = ListProperty(PALETTE["line"])
    border_width = NumericProperty(dp(1))
    radius = NumericProperty(dp(14))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            self.fill_color = Color(*self.background_color)
            self.fill_shape = RoundedRectangle(
                pos=self.pos, size=self.size, radius=[self.radius]
            )
        with self.canvas.after:
            self.outline_color = Color(*self.border_color)
            self.outline_shape = Line(
                rounded_rectangle=(*self.pos, *self.size, self.radius),
                width=self.border_width,
            )
        self.bind(
            pos=self._update_surface,
            size=self._update_surface,
            background_color=self._update_surface,
            border_color=self._update_surface,
            border_width=self._update_surface,
            radius=self._update_surface,
        )

    def _update_surface(self, *_):
        self.fill_color.rgba = self.background_color
        self.fill_shape.pos = self.pos
        self.fill_shape.size = self.size
        self.fill_shape.radius = [self.radius]
        self.outline_color.rgba = self.border_color
        self.outline_shape.rounded_rectangle = (*self.pos, *self.size, self.radius)
        self.outline_shape.width = self.border_width


class TrackActionButton(Button):
    fill = ListProperty(PALETTE["primary"])
    radius = NumericProperty(dp(12))

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.background_normal = ""
        self.background_down = ""
        self.background_color = (0, 0, 0, 0)
        self.color = (1, 1, 1, 1)
        self.bold = True
        with self.canvas.before:
            self.fill_instruction = Color(*self.fill)
            self.shape = RoundedRectangle(
                pos=self.pos, size=self.size, radius=[self.radius]
            )
        self.bind(pos=self._update_shape, size=self._update_shape, fill=self._update_shape)

    def _update_shape(self, *_):
        self.fill_instruction.rgba = self.fill
        self.shape.pos = self.pos
        self.shape.size = self.size
        self.shape.radius = [self.radius]


def _hex_color(value, fallback):
    if isinstance(value, str) and len(value) == 7 and value.startswith("#"):
        try:
            return tuple(
                int(value[index:index + 2], 16) / 255.0
                for index in (1, 3, 5)
            ) + (1,)
        except ValueError:
            pass
    return tuple(fallback) + ((1,) if len(fallback) == 3 else ())


def _format_rupiah(amount):
    return "Rp {:,.0f}".format(amount).replace(",", ".")


class RouteStepRow(BoxLayout):
    MODE_LABELS = {
        "angkot": ("A", "ANGKOT"),
        "damri": ("B", "BUS"),
        "kereta": ("K", "KERETA"),
        "jalan_kaki": ("W", "JALAN"),
    }

    def __init__(self, step, fallback_color, **kwargs):
        super().__init__(
            orientation="horizontal",
            size_hint_y=None,
            height=dp(44),
            spacing=dp(6),
            **kwargs,
        )
        mode = step.get("mode", "angkot")
        color = _hex_color(step.get("color_hex"), fallback_color)
        icon_text, mode_text = self.MODE_LABELS.get(
            mode, (mode[:1].upper(), mode.upper())
        )

        marker_column = BoxLayout(
            orientation="vertical",
            size_hint_x=None,
            width=dp(62),
            spacing=dp(2),
        )
        marker = Surface(
            orientation="vertical",
            size_hint=(None, None),
            size=(dp(24), dp(24)),
            radius=dp(12),
            border_width=dp(0.5),
            background_color=color,
            border_color=color,
        )
        marker.add_widget(Label(
            text=icon_text,
            color=PALETTE["surface"],
            bold=True,
            font_size=dp(11),
        ))
        marker_column.add_widget(marker)
        marker_column.add_widget(Label(
            text=mode_text,
            color=color,
            bold=True,
            font_size=dp(8),
            size_hint_y=None,
            height=dp(11),
        ))
        self.add_widget(marker_column)

        route_code = step.get("route_code") or step.get("route_id", "")
        route_name = step.get("route_name", "")
        route_title = route_name
        if route_code and route_code != route_name:
            route_title = "{} · {}".format(route_code, route_name)
        from_stop = step.get("from_stop") or step.get("from", "Titik awal")
        to_stop = step.get("to_stop") or step.get("to", "Titik tujuan")
        self.detail_label = Label(
            text="{}\nNaik di {} -> Turun di {} · {} mnt".format(
                route_title,
                from_stop,
                to_stop,
                step.get("duration_minutes", 0),
            ),
            color=PALETTE["ink"],
            font_size=dp(10),
            halign="left",
            valign="top",
            size_hint=(1, None),
            height=dp(34),
            text_size=(dp(160), None),
        )
        self.detail_label.bind(
            width=self._sync_detail_text,
            texture_size=self._update_height,
        )
        self.add_widget(self.detail_label)

        fare = step.get("fare_rupiah", 0)
        self.fare_label = Label(
            text=_format_rupiah(fare) if fare else "Gratis",
            color=PALETTE["ink"],
            bold=True,
            font_size=dp(10),
            halign="right",
            valign="top",
            shorten=True,
            max_lines=1,
            size_hint_x=None,
            size_hint_y=None,
            width=dp(76),
            height=dp(18),
        )
        self.fare_label.bind(
            size=lambda widget, size: setattr(widget, "text_size", size)
        )
        self.add_widget(self.fare_label)
        self.bind(size=self._layout_row, parent=self._layout_row)
        self._layout_row()

    def _update_height(self, _widget, texture_size):
        self.detail_label.height = max(dp(34), texture_size[1])
        self.height = max(dp(44), self.detail_label.height)

    def _sync_detail_text(self, widget, width):
        widget.text_size = (max(1, width), None)
        widget.texture_update()

    def _layout_row(self, *_):
        if self.parent is not None and self.width > 0:
            self.do_layout()


class RouteOptionCard(ButtonBehavior, Surface):
    selection = NumericProperty(0)
    expand_progress = NumericProperty(0)
    COLLAPSED_HEIGHT = dp(104)

    def __init__(self, route, color, on_select, **kwargs):
        super().__init__(
            orientation="vertical",
            size_hint_y=None,
            height=self.COLLAPSED_HEIGHT,
            padding=dp(10),
            spacing=dp(5),
            border_width=dp(1),
            **kwargs,
        )
        self.route = route
        self.route_color = tuple(color) + ((1,) if len(color) == 3 else ())
        self.on_select = on_select
        self._detail_height = 0
        self.bind(
            on_release=lambda *_: on_select(),
            selection=self._apply_selection,
            expand_progress=self._apply_expansion,
        )

        header = BoxLayout(size_hint_y=None, height=dp(24), spacing=dp(6))
        title = Label(
            text=route.get("display_name", "Pilihan rute"),
            color=PALETTE["ink"],
            bold=True,
            font_size=dp(12),
            halign="left",
            valign="middle",
        )
        title.bind(size=lambda widget, size: setattr(widget, "text_size", size))
        header.add_widget(title)
        total_fare = Label(
            text=_format_rupiah(route.get("fare_rupiah", 0)),
            color=PALETTE["ink"],
            bold=True,
            font_size=dp(13),
            halign="right",
            valign="middle",
            size_hint_x=None,
            width=dp(88),
        )
        total_fare.bind(
            size=lambda widget, size: setattr(widget, "text_size", size)
        )
        header.add_widget(total_fare)
        self.add_widget(header)

        self.badge_scroll = ScrollView(
            size_hint=(1, None),
            height=dp(25),
            do_scroll_x=True,
            do_scroll_y=False,
            bar_width=0,
        )
        badge_row = BoxLayout(
            orientation="horizontal",
            size_hint=(None, 1),
            spacing=dp(4),
        )
        badge_row.bind(minimum_width=badge_row.setter("width"))
        badges = route.get("route_badges") or [{
            "mode_label": "ANGKOT",
            "route_id": "Trayek",
            "route_name": route.get("route_name", "Angkot"),
        }]
        for index, badge in enumerate(badges):
            if index:
                badge_row.add_widget(Label(
                    text=">",
                    color=PALETTE["muted"],
                    size_hint_x=None,
                    width=dp(10),
                    font_size=dp(10),
                ))
            mode_label = {
                "JALAN": "Jalan Kaki",
                "BUS": "Damri",
                "ANGKOT": "Angkot",
                "KERETA": "Kereta",
            }.get(badge.get("mode_label", ""), badge.get("mode_label", "Rute"))
            route_code = badge.get("route_code") or badge.get("route_id", "")
            text = mode_label if mode_label == "Jalan Kaki" else (
                "{} {}".format(mode_label, route_code) if route_code else mode_label
            )
            badge_color = _hex_color(
                badge.get("color_hex"), self.route_color
            )
            pill = Surface(
                orientation="horizontal",
                size_hint=(None, None),
                height=dp(23),
                padding=[dp(7), dp(1)],
                radius=dp(11),
                border_width=dp(0.7),
                background_color=(
                    badge_color[0], badge_color[1], badge_color[2], 0.10
                ),
                border_color=(
                    badge_color[0], badge_color[1], badge_color[2], 0.5
                ),
            )
            pill.bind(minimum_width=pill.setter("width"))
            badge_label = Label(
                text=text,
                color=badge_color,
                bold=True,
                font_size=dp(9),
                size_hint=(None, 1),
            )
            badge_label.bind(
                texture_size=lambda widget, size: setattr(widget, "width", size[0])
            )
            pill.add_widget(badge_label)
            badge_row.add_widget(pill)
        self.badge_scroll.add_widget(badge_row)
        self.add_widget(self.badge_scroll)

        summary = BoxLayout(size_hint_y=None, height=dp(19), spacing=dp(6))
        summary.add_widget(Label(
            text="{} mnt".format(route.get("duration_minutes", 0)),
            color=PALETTE["muted"],
            font_size=dp(10),
            halign="left",
            valign="middle",
        ))
        times = Label(
            text="{} - {}".format(
                route.get("departure", "--:--"),
                route.get("arrival", "--:--"),
            ),
            color=PALETTE["muted"],
            font_size=dp(10),
            halign="right",
            valign="middle",
            size_hint_x=None,
            width=dp(112),
        )
        times.bind(size=lambda widget, size: setattr(widget, "text_size", size))
        summary.add_widget(times)
        self.add_widget(summary)

        self.details = BoxLayout(
            orientation="vertical",
            size_hint_y=None,
            height=0,
            spacing=dp(6),
            opacity=0,
        )
        self.details.bind(minimum_height=self._set_detail_height)
        for step in route.get("steps", []):
            self.details.add_widget(RouteStepRow(step, self.route_color))
        self.add_widget(self.details)
        self._apply_selection()
        self._apply_expansion()

    def set_selected(self, selected):
        Animation.cancel_all(self, "selection")
        Animation.cancel_all(self, "expand_progress")
        Animation(
            selection=1 if selected else 0,
            duration=0.22,
            t="out_cubic",
        ).start(self)
        Animation(
            expand_progress=1 if selected else 0,
            duration=0.28,
            t="out_cubic",
        ).start(self)

    def _set_detail_height(self, _details, height):
        self._detail_height = height
        self._apply_expansion()

    def _apply_expansion(self, *_):
        progress = self.expand_progress
        self.details.height = self._detail_height * progress
        self.details.opacity = progress
        self.height = self.COLLAPSED_HEIGHT + self._detail_height * progress

    def _apply_selection(self, *_):
        amount = self.selection
        self.border_color = tuple(
            PALETTE["line"][i] * (1 - amount) + self.route_color[i] * amount
            for i in range(4)
        )
        self.border_width = dp(1) + dp(1.5) * amount
        self.background_color = (
            1 - (1 - self.route_color[0]) * amount * 0.06,
            1 - (1 - self.route_color[1]) * amount * 0.06,
            1 - (1 - self.route_color[2]) * amount * 0.06,
            1,
        )
