from kivy.animation import Animation
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.properties import NumericProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.stencilview import StencilView
from kivy.uix.widget import Widget
from kivy.core.window import Keyboard, Window
from kivy.event import EventDispatcher
from kivy.graphics import Color, Ellipse, Line, Rectangle, Triangle

from .theme import PALETTE
from .widgets import Surface, TrackActionButton

try:
    from kivy_garden.mapview import MapLayer, MapView
    from kivy_garden.mapview.source import MapSource
    HAS_MAPVIEW = True
except ImportError:
    MapLayer = Widget
    HAS_MAPVIEW = False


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


class LocationMarkerLayer(MapLayer):
    MARKER_COLORS = (
        (0.10, 0.61, 0.37, 1),
        (0.82, 0.16, 0.18, 1),
    )

    def __init__(self, locations, **kwargs):
        super().__init__(**kwargs)
        self.locations = locations

    def reposition(self):
        map_view = self.parent
        if map_view is None:
            return
        self.canvas.clear()
        radius = dp(12)
        with self.canvas:
            for index, location in enumerate(self.locations):
                x, y = map_view.get_window_xy_from(
                    location["lat"], location["lon"], map_view.zoom
                )
                color = self.MARKER_COLORS[index % len(self.MARKER_COLORS)]
                point = (x, y)
                circle_pos = (x - radius, y + dp(4))
                triangle_points = (
                    x, y,
                    x - dp(8), y + dp(12),
                    x + dp(8), y + dp(12),
                )

                Color(0, 0, 0, 0.22)
                Triangle(points=[
                    x + dp(1), y + dp(1),
                    x - dp(7), y + dp(13),
                    x + dp(9), y + dp(13),
                ])
                Ellipse(pos=(circle_pos[0] + dp(1), circle_pos[1] + dp(1)),
                        size=(radius * 2, radius * 2))
                Color(*color)
                Triangle(points=triangle_points)
                Ellipse(pos=circle_pos, size=(radius * 2, radius * 2))
                Color(1, 1, 1, 1)
                Ellipse(
                    pos=(point[0] - dp(4), point[1] + dp(12)),
                    size=(dp(8), dp(8)),
                )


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
        self.marker_layer = None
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
                map_source=MapSource(
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
                    cache_key="tracksum-osm-https",
                    min_zoom=0,
                    max_zoom=19,
                    attribution=MapSource.attribution_osm,
                ),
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
            self.pin_overlay is not None
            and HAS_MAPVIEW
            and "button" in touch.profile
            and touch.button == "right"
            and self.map.collide_point(*touch.pos)
        ):
            if self.pin_card.collide_point(*touch.pos):
                return True
            map_x, map_y = self.map.to_widget(*touch.pos)
            coordinate = self.map.get_latlon_at(map_x, map_y)
            self.center_on(coordinate.lat, coordinate.lon)
            Clock.schedule_once(self._notify_map_center, 0)
            return True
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
            self.markers.clear()
            return
        if self.marker_layer is not None:
            self.map.remove_layer(self.marker_layer)
            self.marker_layer = None
        self.markers.clear()

    def show_locations(self, start, goal):
        if not HAS_MAPVIEW:
            self.map.set_locations([start, goal])
            return
        self.clear_markers()
        self.markers.extend((start, goal))
        self.marker_layer = LocationMarkerLayer(self.markers)
        self.map.add_layer(self.marker_layer, mode="window")
        self.marker_layer.reposition()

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
        if self.marker_layer is not None:
            self.map.remove_layer(self.marker_layer)
            self.map.add_layer(self.marker_layer, mode="window")
            self.marker_layer.reposition()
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
        self.pin_overlay = FloatLayout(
            size_hint=(None, None),
            pos=self.pos,
            size=self.size,
        )
        self.bind(pos=self._sync_pin_overlay, size=self._sync_pin_overlay)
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
        self.pin_card = card
        self.pin_name_label = Label(
            text="Klik kanan peta atau geser ke titik yang diinginkan",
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

    def _sync_pin_overlay(self, *_):
        if self.pin_overlay is not None:
            self.pin_overlay.pos = self.pos
            self.pin_overlay.size = self.size

    def cancel_pin_drop(self):
        if self.pin_overlay is not None:
            self.unbind(pos=self._sync_pin_overlay, size=self._sync_pin_overlay)
            self.remove_widget(self.pin_overlay)
            self.pin_overlay = None
            self.pin_card = None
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
