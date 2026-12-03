from kivy.animation import Animation
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.properties import ListProperty, NumericProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.stencilview import StencilView
from kivy.uix.widget import Widget
from kivy.core.window import Keyboard, Window
from kivy.event import EventDispatcher
from kivy.graphics import Color, Line, Rectangle, RoundedRectangle

try:
    from kivy_garden.mapview import MapLayer, MapMarker, MapView
    HAS_MAPVIEW = True
except ImportError:
    MapLayer = Widget
    HAS_MAPVIEW = False


PALETTE = {
    "canvas": (0.94, 0.96, 0.98, 1),
    "surface": (1, 1, 1, 1),
    "ink": (0.09, 0.14, 0.21, 1),
    "muted": (0.36, 0.42, 0.50, 1),
    "line": (0.84, 0.88, 0.92, 1),
    "primary": (0.12, 0.34, 0.72, 1),
    "green": (0.10, 0.55, 0.36, 1),
}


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


class RoutePolylineLayer(MapLayer):
    def __init__(self, coordinates, color, segments=None, **kwargs):
        super().__init__(**kwargs)
        self.coordinates = coordinates
        self.route_color = color
        self.segments = segments or []

    def reposition(self):
        map_view = self.parent
        if map_view is None:
            return
        self.canvas.clear()
        with self.canvas:
            segments = self.segments or [{
                "coordinates": self.coordinates,
                "mode": "angkot",
                "color": self.route_color,
            }]
            for segment in segments:
                coordinates = segment["coordinates"]
                if len(coordinates) < 2:
                    continue
                points = []
                for point in coordinates:
                    x, y = map_view.get_window_xy_from(
                        point["lat"], point["lon"], map_view.zoom
                    )
                    points.extend((x, y))
                Color(0.06, 0.10, 0.16, 0.92)
                Line(points=points, width=dp(6), joint="round", cap="round")
                Color(*segment["color"])
                if segment["mode"] == "kereta":
                    Line(
                        points=points,
                        width=dp(4),
                        dash_length=dp(10),
                        dash_offset=dp(5),
                    )
                else:
                    Line(points=points, width=dp(4), joint="round", cap="round")


class CenterCrosshair(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas:
            Color(0.82, 0.16, 0.18, 1)
            self.circle = Line(circle=(0, 0, dp(10)), width=dp(2))
            self.horizontal = Line(points=[], width=dp(2))
            self.vertical = Line(points=[], width=dp(2))
            Color(1, 1, 1, 1)
            self.center_dot = Line(circle=(0, 0, dp(2.5)), width=dp(2))
        self.bind(pos=self._update, size=self._update)

    def _update(self, *_):
        center_x = self.center_x
        center_y = self.center_y
        self.circle.circle = (center_x, center_y, dp(10))
        self.horizontal.points = [
            center_x - dp(17), center_y, center_x + dp(17), center_y
        ]
        self.vertical.points = [
            center_x, center_y - dp(17), center_x, center_y + dp(17)
        ]
        self.center_dot.circle = (center_x, center_y, dp(2.5))


class CameraTween(EventDispatcher):
    progress = NumericProperty(0)


def paint_background(widget, color):
    with widget.canvas.before:
        Color(*color)
        rectangle = Rectangle(pos=widget.pos, size=widget.size)

    def update_rectangle(instance, *_):
        rectangle.pos = instance.pos
        rectangle.size = instance.size

    widget.bind(pos=update_rectangle, size=update_rectangle)


class FallbackMap(Widget):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.points = []
        self.markers = []
        self.canvas_color = (0.12, 0.16, 0.22)
        self.bind(size=self.redraw, pos=self.redraw)

    def set_route(self, polyline, color):
        self.points = polyline
        self.route_color = color
        self.redraw()

    def set_locations(self, locations):
        self.markers = locations
        self.redraw()

    def redraw(self, *args):
        self.canvas.before.clear()
        self.canvas.clear()
        with self.canvas.before:
            Color(*self.canvas_color)
            Rectangle(pos=self.pos, size=self.size)
        if not self.points:
            return

        all_lats = [p["lat"] for p in self.points]
        all_lons = [p["lon"] for p in self.points]
        if len(all_lats) == 1:
            all_lats.append(all_lats[0] + 0.001)
            all_lons.append(all_lons[0] + 0.001)
        lat_min, lat_max = min(all_lats), max(all_lats)
        lon_min, lon_max = min(all_lons), max(all_lons)
        lat_span = max(lat_max - lat_min, 0.001)
        lon_span = max(lon_max - lon_min, 0.001)

        def xy(point):
            x = self.x + 30 + (point["lon"] - lon_min) / lon_span * (self.width - 60)
            y = self.y + 30 + (point["lat"] - lat_min) / lat_span * (self.height - 60)
            return x, y

        window_points = [coordinate for point in self.points for coordinate in xy(point)]
        with self.canvas:
            Color(0.06, 0.10, 0.16, 0.92)
            if len(window_points) >= 4:
                Line(points=window_points, width=dp(6), joint="round", cap="round")
            Color(*getattr(self, "route_color", (0.2, 0.6, 1.0)))
            if len(window_points) >= 4:
                Line(points=window_points, width=dp(4), joint="round", cap="round")
            for point in self.points:
                x, y = xy(point)
                Color(1, 1, 1, 1)
                Line(circle=(x, y, dp(5)), width=dp(2))


class RouteMap(StencilView):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.markers = []
        self.route_layer = None
        self.pin_overlay = None
        self.pin_center_callback = None
        self.fallback_center = (-6.9175, 107.6191)
        self._pressed_ctrl_keys = set()
        self._ctrl_zoom_touch = None
        self._ctrl_zoom_last_y = None
        if HAS_MAPVIEW:
            self.map = MapView(
                lat=-6.9175, lon=107.6191, zoom=12,
                double_tap_zoom=True,
                size_hint=(None, None),
                pos=self.pos,
                size=self.size,
            )
            self.map._scatter.do_scale = False
            Window.bind(on_key_down=self._on_key_down, on_key_up=self._on_key_up)
            Window.bind(on_focus=self._on_window_focus)
            self.add_widget(self.map)
        else:
            self.map = FallbackMap(
                size_hint=(None, None), pos=self.pos, size=self.size
            )
            self.add_widget(self.map)
        self.bind(pos=self._sync_map_geometry, size=self._sync_map_geometry)
        self._sync_map_geometry()

    def _sync_map_geometry(self, *_):
        self.map.pos = self.pos
        self.map.size = self.size

    def _set_ctrl_scale(self, enabled):
        if HAS_MAPVIEW:
            self.map._scatter.do_scale = enabled

    def _on_key_down(self, _window, key, *_):
        if key in (Keyboard.keycodes["lctrl"], Keyboard.keycodes["rctrl"]):
            self._pressed_ctrl_keys.add(key)
            self._set_ctrl_scale(True)

    def _on_key_up(self, _window, key, *_):
        if key in self._pressed_ctrl_keys:
            self._pressed_ctrl_keys.discard(key)
            self._set_ctrl_scale(bool(self._pressed_ctrl_keys))

    def _on_window_focus(self, _window, focused):
        if not focused and self._pressed_ctrl_keys:
            self._pressed_ctrl_keys.clear()
            self._set_ctrl_scale(False)

    def unbind_keyboard(self):
        if HAS_MAPVIEW:
            Window.unbind(
                on_key_down=self._on_key_down,
                on_key_up=self._on_key_up,
                on_focus=self._on_window_focus,
            )
            self._pressed_ctrl_keys.clear()
            self._set_ctrl_scale(False)

    def on_touch_down(self, touch):
        if (
            HAS_MAPVIEW
            and self._pressed_ctrl_keys
            and "button" in touch.profile
            and touch.button == "left"
            and self.collide_point(*touch.pos)
        ):
            self._ctrl_zoom_touch = touch.uid
            self._ctrl_zoom_last_y = touch.y
            touch.grab(self)
            return True
        return super().on_touch_down(touch)

    def on_touch_move(self, touch):
        if touch.grab_current is self and touch.uid == self._ctrl_zoom_touch:
            if self._pressed_ctrl_keys:
                delta_y = touch.y - self._ctrl_zoom_last_y
                self._ctrl_zoom_last_y = touch.y
                if delta_y:
                    self.map.animated_diff_scale_at(
                        delta_y / dp(120), *touch.pos
                    )
            return True
        return super().on_touch_move(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is self and touch.uid == self._ctrl_zoom_touch:
            touch.ungrab(self)
            self._ctrl_zoom_touch = None
            self._ctrl_zoom_last_y = None
            return True
        return super().on_touch_up(touch)

    def clear_markers(self):
        if not HAS_MAPVIEW:
            self.map.set_locations([])
            return
        for marker in self.markers:
            self.map.remove_marker(marker)
        self.markers.clear()

    def show_locations(self, start, goal):
        if not HAS_MAPVIEW:
            self.map.set_locations([start, goal])
            return
        self.clear_markers()
        for stop in (start, goal):
            marker = MapMarker(lat=stop["lat"], lon=stop["lon"])
            self.markers.append(marker)
            self.map.add_marker(marker)

    def show_route(self, polyline, color, segments=None):
        if not HAS_MAPVIEW:
            self.map.set_route(polyline, color)
            return
        if not polyline:
            return
        if self.route_layer is not None:
            self.map.remove_layer(self.route_layer)
        self.route_layer = RoutePolylineLayer(polyline, color, segments)
        self.map.add_layer(self.route_layer, mode="window")
        self.route_layer.reposition()
        self.focus_route(polyline)

    def clear_route(self):
        if self.route_layer is not None and HAS_MAPVIEW:
            self.map.remove_layer(self.route_layer)
            self.route_layer = None
        elif not HAS_MAPVIEW:
            self.map.set_route([], (0.2, 0.6, 1.0))

    def center_coordinates(self):
        if HAS_MAPVIEW:
            return self.map.lat, self.map.lon
        return self.fallback_center

    def center_on(self, lat, lon):
        self.fallback_center = (lat, lon)
        if HAS_MAPVIEW:
            self.map.center_on(lat, lon)

    def begin_pin_drop(self, on_confirm, on_cancel, on_center_change):
        self.cancel_pin_drop()
        self.pin_center_callback = on_center_change
        self.pin_overlay = FloatLayout()
        crosshair = CenterCrosshair(
            size_hint=(None, None),
            size=(dp(42), dp(42)),
            pos_hint={"center_x": 0.5, "center_y": 0.5},
        )
        self.pin_overlay.add_widget(crosshair)

        card = Surface(
            orientation="vertical",
            size_hint=(0.84, None),
            height=dp(126),
            padding=dp(12),
            spacing=dp(5),
            pos_hint={"center_x": 0.5, "y": 0.035},
            background_color=PALETTE["surface"],
            border_color=PALETTE["line"],
        )
        self.pin_name_label = Label(
            text="Mengambil nama jalan...",
            color=PALETTE["ink"],
            bold=True,
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(25),
        )
        self.pin_name_label.bind(
            size=lambda widget, size: setattr(widget, "text_size", size)
        )
        self.pin_coordinates_label = Label(
            text="",
            color=PALETTE["muted"],
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(22),
        )
        self.pin_coordinates_label.bind(
            size=lambda widget, size: setattr(widget, "text_size", size)
        )
        actions = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        cancel = TrackActionButton(
            text="Batal",
            fill=(0.89, 0.92, 0.96, 1),
            color=PALETTE["primary"],
        )
        confirm = TrackActionButton(text="Tetapkan Lokasi Ini")
        cancel.bind(on_release=lambda *_: on_cancel())
        confirm.bind(on_release=lambda *_: on_confirm())
        actions.add_widget(cancel)
        actions.add_widget(confirm)
        card.add_widget(self.pin_name_label)
        card.add_widget(self.pin_coordinates_label)
        card.add_widget(actions)
        self.pin_overlay.add_widget(card)
        self.add_widget(self.pin_overlay)
        if HAS_MAPVIEW:
            self.map.bind(lat=self._notify_map_center, lon=self._notify_map_center)
        self._notify_map_center()

    def cancel_pin_drop(self):
        if self.pin_overlay is not None:
            self.remove_widget(self.pin_overlay)
            self.pin_overlay = None
        if HAS_MAPVIEW and self.pin_center_callback is not None:
            self.map.unbind(lat=self._notify_map_center, lon=self._notify_map_center)
        self.pin_center_callback = None

    def show_pin_status(self, name, lat, lon):
        if self.pin_overlay is None:
            return
        self.pin_name_label.text = name
        self.pin_coordinates_label.text = "{:.6f}, {:.6f}".format(lat, lon)

    def _notify_map_center(self, *_):
        if self.pin_center_callback is not None:
            lat, lon = self.center_coordinates()
            self.pin_center_callback(lat, lon)

    def focus_route(self, polyline):
        lats = [point["lat"] for point in polyline]
        lons = [point["lon"] for point in polyline]
        south, north = min(lats), max(lats)
        west, east = min(lons), max(lons)
        center_lat = (south + north) / 2
        center_lon = (west + east) / 2

        if not HAS_MAPVIEW:
            return
        source = self.map.map_source
        min_zoom = source.get_min_zoom()
        max_zoom = min(source.get_max_zoom(), 17)
        zoom = min_zoom
        for candidate in range(max_zoom, min_zoom - 1, -1):
            route_width = abs(
                source.get_x(candidate, east) - source.get_x(candidate, west)
            ) * self.map.scale
            route_height = abs(
                source.get_y(candidate, north) - source.get_y(candidate, south)
            ) * self.map.scale
            if route_width <= self.map.width * 0.76 and route_height <= self.map.height * 0.76:
                zoom = candidate
                break

        if not hasattr(self, "camera_tween"):
            self.camera_tween = CameraTween()
        Animation.cancel_all(self.camera_tween, "progress")
        Animation.cancel_all(self.map._scatter, "scale")
        self.camera_tween.progress = 0
        start_lat, start_lon = self.map.lat, self.map.lon
        pan = Animation(progress=1, duration=0.48, t="out_cubic")
        pan.bind(on_progress=lambda _animation, _widget, value: self.map.center_on(
            start_lat + (center_lat - start_lat) * value,
            start_lon + (center_lon - start_lon) * value,
        ))
        pan.start(self.camera_tween)
        Clock.unschedule(self.map._animate_scale)
        self.map._scale_target_anim = False
        self.map._scale_target = 0
        self.map.animated_diff_scale_at(zoom - int(self.map.zoom), *self.map.center)


