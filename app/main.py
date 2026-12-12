import sys
import json
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from kivy.config import Config

Config.set("input", "mouse", "mouse,disable_multitouch")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))

from kivy.app import App
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.core.window import Window

try:
    from kivymd.app import MDApp
    HAS_MD = True
except ImportError:
    HAS_MD = False

from engine_loader import EngineLoader
from crowdsource import save_report
from location_service import (
    LocationService,
    LocationServiceError,
    Place,
)
from ui import (
    PALETTE,
    Surface,
    TrackActionButton,
    RouteOptionCard,
    RouteMap,
    hex_color,
    paint_background,
)


class TrackSumApp(MDApp if HAS_MD else App):
    ROUTE_COLORS = [
        (0.88, 0.20, 0.20),
        (1.00, 0.62, 0.05),
        (0.18, 0.60, 0.32),
        (0.20, 0.45, 0.85),
    ]
    ROUTE_TITLES = [
        "Tercepat / Mahal",
        "Cepat & Seimbang",
        "Hemat & Santai",
        "Termurah / Lambat",
    ]

    def build(self):
        Window.clearcolor = (0.95, 0.96, 0.98, 1)
        self.title = "TrackSum - Bandung"
        self.executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tracksum")
        self._engine_lock = threading.Lock()
        self._route_generation = 0
        self._place_search_generation = 0
        self._pin_generation = 0
        self._pin_reverse_event = None

        try:
            self.engine = EngineLoader()
            self.stops = self.engine.list_stops()
        except Exception as exc:
            self.engine_error = str(exc)
            self.engine = None
            self.stops = []
        self.route_data = json.loads(
            (ROOT / "data" / "bandung_routes.json").read_text(encoding="utf-8")
        )
        self.location_service = LocationService()

        root = BoxLayout(orientation="horizontal", padding=dp(14), spacing=dp(14))
        self.root_layout = root
        paint_background(root, PALETTE["canvas"])
        sidebar = Surface(
            orientation="vertical",
            size_hint=(0.37, 1),
            padding=[dp(14), dp(8), dp(14), dp(10)],
            spacing=dp(7),
            radius=dp(20),
            background_color=PALETTE["surface"],
            border_color=(0.88, 0.90, 0.93, 1),
            border_width=dp(0.8),
        )
        self.sidebar = sidebar
        sidebar.add_widget(Label(
            text="TrackSum",
            color=PALETTE["ink"],
            bold=True,
            font_size=dp(24),
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(38),
        ))
        sidebar.add_widget(Label(
            text="Angkot, bus, dan kereta Bandung Raya.",
            color=PALETTE["muted"],
            font_size=dp(12),
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(20),
        ))

        locations = Surface(
            orientation="vertical",
            size_hint_y=None,
            height=dp(126),
            padding=[dp(8), dp(6)],
            spacing=dp(4),
            radius=dp(14),
            background_color=(0.97, 0.98, 1, 1),
            border_color=PALETTE["line"],
        )
        self.start_place = self._place_for_stop("alun_alun")
        self.goal_place = self._place_for_stop("ledeng")
        self.start_button = self._location_button("A")
        self.goal_button = self._location_button("B")
        self._update_location_buttons()
        locations.add_widget(self._location_row(self.start_button, "A", (0.12, 0.55, 0.36, 1)))
        locations.add_widget(self._location_row(self.goal_button, "B", (0.83, 0.25, 0.24, 1)))
        sidebar.add_widget(locations)

        swap_row = BoxLayout(size_hint_y=None, height=dp(30))
        swap_row.add_widget(Widget())
        swap = Button(
            text="Tukar arah",
            size_hint=(None, 1),
            width=dp(124),
            color=PALETTE["primary"],
            background_normal="",
            background_color=(0, 0, 0, 0),
        )
        swap.bind(on_release=lambda *_: self.swap_locations())
        swap_row.add_widget(swap)
        sidebar.add_widget(swap_row)

        departure_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        departure_row.add_widget(Label(
            text="Berangkat",
            color=PALETTE["muted"],
            size_hint_x=None,
            width=dp(86),
            halign="left",
        ))
        self.time_field = TextInput(
            text="07:30",
            multiline=False,
            size_hint_y=None,
            height=dp(40),
            font_size=dp(15),
            foreground_color=PALETTE["ink"],
            cursor_color=PALETTE["primary"],
            background_normal="",
            background_active="",
            background_color=(0.96, 0.97, 0.99, 1),
            padding=[dp(12), dp(10)],
        )
        departure_row.add_widget(self.time_field)
        sidebar.add_widget(departure_row)
        self.time_field.bind(text=lambda *_: self._schedule_auto_route())
        self.route_status = Label(
            text="Pencarian rute otomatis aktif.",
            color=PALETTE["muted"],
            font_size=dp(11),
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(22),
        )
        self.route_status.bind(
            width=lambda widget, width: setattr(
                widget, "text_size", (width, None)
            ),
            texture_size=lambda widget, size: setattr(
                widget, "height", max(dp(22), size[1])
            ),
        )
        sidebar.add_widget(self.route_status)
        sidebar.add_widget(Label(
            text="PILIHAN RUTE",
            color=PALETTE["muted"],
            bold=True,
            font_size=dp(11),
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(22),
        ))

        self.route_list = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8))
        self.route_list.bind(minimum_height=self.route_list.setter("height"))
        scroll = ScrollView(size_hint=(1, 1), bar_width=dp(5), do_scroll_x=False)
        scroll.add_widget(self.route_list)
        sidebar.add_widget(scroll)

        report_button = TrackActionButton(
            text="!  Lapor Tarif / Macet",
            size_hint_y=None,
            height=dp(44),
            fill=(0.91, 0.94, 0.98, 1),
            radius=dp(12),
        )
        report_button.color = PALETTE["primary"]
        report_button.bind(on_release=lambda *_: self.open_report_dialog())
        sidebar.add_widget(report_button)

        self.map_panel = RouteMap(size_hint=(0.63, 1))
        root.add_widget(sidebar)
        root.add_widget(self.map_panel)
        self._route_trigger = Clock.create_trigger(self._start_route_search, 0.25)
        Clock.schedule_once(lambda *_: self.populate_initial_state(), 0.1)
        return root

    def on_stop(self):
        if hasattr(self, "executor"):
            self.executor.shutdown(wait=False, cancel_futures=True)
        if hasattr(self, "map_panel"):
            self.map_panel.unbind_keyboard()

    def _stop_by_id(self, stop_id):
        return next((stop for stop in self.stops if stop["id"] == stop_id), None)

    def _place_for_stop(self, stop_id):
        stop = self._stop_by_id(stop_id)
        if stop is None:
            raise LocationServiceError("Halte lokal tidak ditemukan: " + stop_id)
        return Place(
            id=stop["id"],
            name=stop["name"],
            lat=stop["lat"],
            lon=stop["lon"],
            source="local",
        )

    @staticmethod
    def get_text(field):
        return field.text.strip()

    def _location_button(self, pin):
        button = Button(
            text="Pilih lokasi",
            halign="left",
            valign="middle",
            color=PALETTE["ink"],
            font_size=dp(14),
            background_normal="",
            background_color=(0, 0, 0, 0),
        )
        button.bind(size=lambda widget, size: setattr(widget, "text_size", (size[0], None)))
        button.bind(on_release=lambda *_: self.open_location_menu(pin))
        return button

    def _update_location_buttons(self):
        if hasattr(self, "start_button"):
            self.start_button.text = self.start_place.name
        if hasattr(self, "goal_button"):
            self.goal_button.text = self.goal_place.name

    def _location_row(self, button, pin, color):
        row = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        pin_label = Label(
            text=pin,
            color=color,
            bold=True,
            font_size=dp(16),
            size_hint_x=None,
            width=dp(28),
        )
        row.add_widget(pin_label)
        row.add_widget(button)
        return row

    def open_location_menu(self, pin):
        content = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(8))
        popup = Popup(
            title="Pilih titik " + ("awal" if pin == "A" else "tujuan"),
            content=content,
            size_hint=(0.62, 0.34),
            opacity=0,
        )

        def choose(action):
            popup.dismiss()
            Clock.schedule_once(lambda _dt: action(), 0.12)

        actions = (
            ("Gunakan Lokasi Saya", lambda: self.request_current_location(pin)),
            ("Cari Nama Tempat / POI", lambda: self.open_place_search(pin)),
            ("Pilih Titik di Peta", lambda: self.enter_pin_drop(pin)),
        )
        for title, action in actions:
            button = TrackActionButton(
                text=title,
                size_hint_y=None,
                height=dp(48),
                fill=PALETTE["primary"],
            )
            button.bind(on_release=lambda *_args, callback=action: choose(callback))
            content.add_widget(button)
        popup.open()
        Animation(opacity=1, duration=0.2, t="out_quad").start(popup)

    def _set_location(self, pin, place):
        if pin == "A":
            self.start_place = place
        else:
            self.goal_place = place
        self._update_location_buttons()
        self._schedule_auto_route()

    def request_current_location(self, pin):
        if self.location_service is None:
            self.show_popup(
                "Layanan lokasi tidak siap",
                getattr(self, "location_error", "LocationService tidak tersedia."),
            )
            return
        self.route_status.text = "Mengambil lokasi perangkat..."
        future = self.executor.submit(self.location_service.get_current_location)

        def complete(done):
            def update(_dt):
                try:
                    place = done.result()
                except Exception as exc:
                    self.route_status.text = "Lokasi gagal diperoleh."
                    self.show_popup("Lokasi tidak tersedia", str(exc))
                    return
                self._set_location(pin, place)

            Clock.schedule_once(update, 0)

        future.add_done_callback(complete)

    def open_place_search(self, pin):
        content = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        search = TextInput(
            hint_text="Nama tempat, halte, atau stasiun",
            multiline=False,
            size_hint_y=None,
            height=dp(44),
            foreground_color=PALETTE["ink"],
            background_normal="",
            background_active="",
            background_color=(0.96, 0.97, 0.99, 1),
            padding=[dp(12), dp(10)],
        )
        status = Label(
            text="Hasil halte lokal ditampilkan lebih dahulu.",
            color=PALETTE["muted"],
            size_hint_y=None,
            height=dp(28),
            halign="left",
        )
        options = GridLayout(cols=1, spacing=dp(5), size_hint_y=None)
        options.bind(minimum_height=options.setter("height"))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(options)
        content.add_widget(search)
        content.add_widget(status)
        content.add_widget(scroll)
        popup = Popup(
            title="Cari lokasi " + ("awal" if pin == "A" else "tujuan"),
            content=content,
            size_hint=(0.66, 0.72),
            opacity=0,
        )
        search_state = {"generation": 0, "event": None}

        def populate(places, remote_error=None):
            options.clear_widgets()
            if remote_error:
                status.text = "Pencarian online gagal: {}".format(
                    remote_error[:100]
                )
            elif places:
                status.text = "Pilih hasil lokasi."
            else:
                status.text = "Tidak ada hasil. Coba nama tempat lain."
            for place in places:
                item = Button(
                    text="{}  -  {}".format(
                        place.name,
                        "Lokal" if place.source == "local" else "OpenStreetMap",
                    ),
                    color=PALETTE["ink"],
                    halign="left",
                    size_hint_y=None,
                    height=dp(48),
                    background_normal="",
                    background_color=(0.97, 0.98, 1, 1),
                )
                item.bind(
                    on_release=lambda _button, selected=place: choose(selected)
                )
                options.add_widget(item)

        def finish_search(done, generation):
            def update(_dt):
                if generation != search_state["generation"] or not popup.is_open:
                    return
                try:
                    result = done.result()
                except Exception as exc:
                    status.text = "Pencarian online gagal: {}".format(exc)
                    return
                populate(result.places, result.remote_error)

            Clock.schedule_once(update, 0)

        def search_remote(query, generation):
            if not query:
                return
            future = self.executor.submit(
                self.location_service.search_places, query, 8
            )
            future.add_done_callback(
                lambda done: finish_search(done, generation)
            )

        def on_query(_field, query):
            search_state["generation"] += 1
            generation = search_state["generation"]
            if search_state["event"] is not None:
                search_state["event"].cancel()
            local = (
                self.location_service.search_local(query, 8)
                if query.strip() else self.location_service.local_stops[:8]
            )
            populate(local)
            search_state["event"] = Clock.schedule_once(
                lambda _dt: search_remote(query.strip(), generation), 0.65
            )

        def choose(place):
            if search_state["event"] is not None:
                search_state["event"].cancel()
            popup.dismiss()
            self._set_location(pin, place)

        search.bind(text=on_query)
        populate(self.location_service.local_stops[:8])
        popup.open()
        Animation(opacity=1, duration=0.2, t="out_quad").start(popup)

    def enter_pin_drop(self, pin):
        self.pin_mode = pin
        self._pin_place_name = None
        self._pin_geocoded_coordinates = None
        self.root_layout.padding = 0
        self.root_layout.spacing = 0
        self.sidebar.disabled = True
        self.map_panel.begin_pin_drop(
            self.confirm_pin_drop,
            self.cancel_pin_drop,
            self._on_pin_center_change,
        )
        Animation(
            size_hint_x=0,
            opacity=0,
            duration=0.28,
            t="out_cubic",
        ).start(self.sidebar)
        Animation(size_hint_x=1, duration=0.28, t="out_cubic").start(
            self.map_panel
        )

    def cancel_pin_drop(self):
        self._pin_generation += 1
        if self._pin_reverse_event is not None:
            self._pin_reverse_event.cancel()
            self._pin_reverse_event = None
        self.map_panel.cancel_pin_drop()
        self.pin_mode = None
        self._restore_sidebar()

    def _restore_sidebar(self):
        self.sidebar.disabled = False
        self.root_layout.padding = dp(14)
        self.root_layout.spacing = dp(14)
        Animation(
            size_hint_x=0.37,
            opacity=1,
            duration=0.28,
            t="out_cubic",
        ).start(self.sidebar)
        Animation(size_hint_x=0.63, duration=0.28, t="out_cubic").start(
            self.map_panel
        )

    def _on_pin_center_change(self, lat, lon):
        self._pin_generation += 1
        generation = self._pin_generation
        self._pin_place_name = None
        self._pin_geocoded_coordinates = None
        self.map_panel.show_pin_status(
            "Klik kanan peta untuk memilih titik - mencari nama jalan...",
            lat,
            lon,
        )
        if self._pin_reverse_event is not None:
            self._pin_reverse_event.cancel()
        self._pin_reverse_event = Clock.schedule_once(
            lambda _dt: self._submit_pin_reverse(lat, lon, generation), 1.0
        )

    def _submit_pin_reverse(self, lat, lon, generation):
        if self.location_service is None:
            self._pin_place_name = None
            self.map_panel.show_pin_status(
                "Nama tempat tidak tersedia", lat, lon
            )
            return
        future = self.executor.submit(
            self.location_service.reverse_geocode, lat, lon
        )

        def complete(done):
            def update(_dt):
                if generation != self._pin_generation or self.pin_mode is None:
                    return
                try:
                    place = done.result()
                except Exception as exc:
                    self._pin_place_name = None
                    self.map_panel.show_pin_status(
                        "Nama tempat tidak tersedia: {}".format(exc), lat, lon
                    )
                    return
                self._pin_place_name = place.name
                self._pin_geocoded_coordinates = (lat, lon)
                self.map_panel.show_pin_status(place.name, lat, lon)

            Clock.schedule_once(update, 0)

        future.add_done_callback(complete)

    def confirm_pin_drop(self):
        pin = self.pin_mode
        if pin not in ("A", "B"):
            return
        lat, lon = self.map_panel.center_coordinates()
        if not (
            math.isfinite(lat)
            and math.isfinite(lon)
            and -90 <= lat <= 90
            and -180 <= lon <= 180
        ):
            self.route_status.text = "Koordinat titik peta tidak valid."
            return
        is_current_name = (
            self._pin_geocoded_coordinates is not None
            and abs(self._pin_geocoded_coordinates[0] - lat) < 1e-5
            and abs(self._pin_geocoded_coordinates[1] - lon) < 1e-5
        )
        name = self._pin_place_name if is_current_name else None
        place = Place(
            id="pin-{}-{:.6f}-{:.6f}".format(pin, lat, lon),
            name=name or "Titik peta ({:.5f}, {:.5f})".format(lat, lon),
            lat=lat,
            lon=lon,
            source="pin_drop",
        )
        self.cancel_pin_drop()
        self._set_location(pin, place)

    def swap_locations(self):
        self.start_place, self.goal_place = self.goal_place, self.start_place
        self._update_location_buttons()
        self._schedule_auto_route()

    def populate_initial_state(self):
        if self.engine is None:
            self.show_popup(
                "Engine belum siap",
                getattr(self, "engine_error", "Library native tidak ditemukan."),
            )
            return
        self._schedule_auto_route()

    @staticmethod
    def parse_waypoints(edge, reverse=False):
        points = [
            {"lat": coordinate[1], "lon": coordinate[0]}
            for coordinate in edge.get("waypoints", [])
        ]
        if reverse:
            points.reverse()
        return points

    @staticmethod
    def decode_polyline6(encoded):
        def decode_value(index):
            result = 0
            shift = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1f) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            return delta, index

        coordinates = []
        latitude = longitude = index = 0
        while index < len(encoded):
            delta, index = decode_value(index)
            latitude += delta
            delta, index = decode_value(index)
            longitude += delta
            coordinates.append({
                "lat": latitude / 1_000_000,
                "lon": longitude / 1_000_000,
            })
        return coordinates

    def _find_edge(self, route_id, start_id, goal_id):
        routes = self.route_data["routes"]
        edge = next((
            candidate for candidate in routes
            if candidate["route_id"] == route_id
            and candidate["from"] == start_id
            and candidate["to"] == goal_id
        ), None)
        if edge is not None:
            return edge, False
        edge = next((
            candidate for candidate in routes
            if candidate["route_id"] == route_id
            and candidate["from"] == goal_id
            and candidate["to"] == start_id
        ), None)
        return edge, edge is not None

    def _route_edge_path(self, route_id, start_id, goal_id):
        if start_id == goal_id:
            stop = next(
                (stop for stop in self.stops if stop["id"] == start_id),
                None,
            )
            return [] if stop is None else [{
                "lat": stop["lat"], "lon": stop["lon"]
            }]

        adjacency = {}
        for edge in self.route_data["routes"]:
            if edge.get("route_id") != route_id:
                continue
            adjacency.setdefault(edge["from"], []).append(
                (edge["to"], edge, False)
            )
            if self.route_data.get("bidirectional") or edge.get(
                "reverse_departure_minutes"
            ):
                adjacency.setdefault(edge["to"], []).append(
                    (edge["from"], edge, True)
                )

        queue = [start_id]
        parent = {start_id: None}
        cursor = 0
        while cursor < len(queue) and goal_id not in parent:
            current = queue[cursor]
            cursor += 1
            for next_stop, edge, reverse in adjacency.get(current, []):
                if next_stop in parent:
                    continue
                parent[next_stop] = (current, edge, reverse)
                queue.append(next_stop)

        if goal_id not in parent:
            return []
        edge_path = []
        current = goal_id
        while current != start_id:
            previous, edge, reverse = parent[current]
            edge_path.append((edge, reverse))
            current = previous
        edge_path.reverse()

        coordinates = []
        for edge, reverse in edge_path:
            points = self._edge_coordinates(edge, reverse)
            if coordinates and points and coordinates[-1] == points[0]:
                points = points[1:]
            coordinates.extend(points)
        return coordinates

    def _reference_geometry(self, reference, visited):
        detailed = self.route_data.get("detailed_geometries", {})
        if reference in detailed:
            start_id, goal_id = reference.split(">", 1)
            return self.decode_polyline6(detailed[reference]), start_id, goal_id
        route_id, separator, endpoints = reference.partition(":")
        if not separator or ">" not in endpoints:
            return [], "", ""
        start_id, goal_id = endpoints.split(">", 1)
        edge, reverse = self._find_edge(route_id, start_id, goal_id)
        if edge is None:
            return [], "", ""
        return self._edge_coordinates(edge, reverse, visited), start_id, goal_id

    def _edge_coordinates(self, edge, reverse=False, visited=None):
        if edge is None:
            return []
        visited = set() if visited is None else visited
        identity = (edge["route_id"], edge["from"], edge["to"], reverse)
        if identity in visited:
            return []
        visited.add(identity)

        edge_start = edge["to"] if reverse else edge["from"]
        edge_goal = edge["from"] if reverse else edge["to"]
        stops = {stop["id"]: stop for stop in self.stops}
        start = stops.get(edge_start)
        goal = stops.get(edge_goal)
        if start is None or goal is None:
            return []

        reference = edge.get("geometry_ref")
        if reference:
            points, ref_start, ref_goal = self._reference_geometry(
                reference, visited
            )
            if ref_start == edge_start and ref_goal == edge_goal:
                return points
            if ref_start == edge_goal and ref_goal == edge_start:
                return list(reversed(points))

        stored_key = "{}>{}".format(edge["from"], edge["to"])
        encoded = self.route_data.get("detailed_geometries", {}).get(stored_key)
        if encoded:
            waypoints = self.decode_polyline6(encoded)
        else:
            waypoints = self.parse_waypoints(edge)
        if reverse:
            waypoints.reverse()
        points = [{"lat": start["lat"], "lon": start["lon"]}]
        points.extend(waypoints)
        points.append({"lat": goal["lat"], "lon": goal["lon"]})
        return points

    def _route_color(self, route_id, mode, color_hex=None):
        metadata = next((
            entry for entry in self.route_data.get("route_catalog", [])
            if entry.get("route_id") == route_id
        ), {})
        value = color_hex or metadata.get("route_color")
        fallback = {
            "damri": (0.02, 0.39, 0.69),
            "kereta": (0.84, 0.11, 0.14),
            "jalan_kaki": (0.40, 0.44, 0.49),
        }.get(mode, PALETTE["green"][:3])
        return hex_color(value, fallback)[:3]

    def route_segments(self, route):
        stops_by_name = {stop["name"]: stop for stop in self.stops}
        segments = []
        for step in route.get("steps", []):
            coordinates = step.get("coordinates")
            if coordinates is None:
                start = stops_by_name.get(step.get("from"))
                goal = stops_by_name.get(step.get("to"))
                if start is None or goal is None:
                    continue
                coordinates = self._route_edge_path(
                    step.get("route_id", ""),
                    start["id"],
                    goal["id"],
                )
                if not coordinates:
                    coordinates = [
                        {"lat": start["lat"], "lon": start["lon"]},
                        {"lat": goal["lat"], "lon": goal["lon"]},
                    ]
            segments.append({
                "mode": step.get("mode", "angkot"),
                "color": self._route_color(
                    step.get("route_id", ""),
                    step.get("mode", "angkot"),
                    step.get("color_hex"),
                ),
                "coordinates": coordinates,
            })
        return segments

    def route_geometry(self, route):
        geometry = []
        segments = self.route_segments(route)
        route["map_segments"] = segments
        for segment in segments:
            for point in segment["coordinates"]:
                if not geometry or (
                    abs(geometry[-1]["lat"] - point["lat"]) > 1e-7
                    or abs(geometry[-1]["lon"] - point["lon"]) > 1e-7
                ):
                    geometry.append(point)
        return geometry

    def _route_badges(self, route):
        known = {
            entry["route_id"]: entry
            for entry in self.route_data.get("route_catalog", [])
        }
        badges = []
        seen = set()
        for step in route.get("steps", []):
            route_id = step.get("route_id", "")
            mode = step.get("mode", "angkot")
            key = (route_id, mode)
            if route_id and key not in seen:
                seen.add(key)
                metadata = known.get(route_id, {})
                mode_label = {
                    "angkot": "ANGKOT",
                    "damri": "BUS",
                    "kereta": "KERETA",
                    "jalan_kaki": "JALAN",
                }.get(mode, mode.upper())
                color_hex = (
                    step.get("color_hex") or metadata.get("route_color")
                )
                if not color_hex and mode == "jalan_kaki":
                    color_hex = "#707070"
                badges.append({
                    "mode_label": mode_label,
                    "route_id": route_id,
                    "route_code": (
                        step.get("route_code")
                        or metadata.get("route_code")
                        or route_id
                    ),
                    "route_name": metadata.get(
                        "route_name", step.get("route_name", "Trayek")
                    ),
                    "color_hex": color_hex,
                })
        return badges or [{
            "mode_label": "ANGKOT",
            "route_id": "Trayek",
            "route_name": "Bandung",
        }]

    def order_routes(self, routes):
        candidates = [dict(route) for route in routes]
        if not candidates:
            return []
        if len(candidates) < 2:
            for index, route in enumerate(candidates):
                route["display_name"] = "Rute tersedia"
                route["route_badges"] = self._route_badges(route)
                route["map_geometry"] = self.route_geometry(route)
            return candidates

        maximum_fare = max(route["fare_rupiah"] for route in candidates)
        minimum_fare = min(route["fare_rupiah"] for route in candidates)
        maximum_duration = max(route["duration_minutes"] for route in candidates)
        fastest = min(
            range(len(candidates)),
            key=lambda index: (
                candidates[index]["duration_minutes"],
                -candidates[index]["fare_rupiah"],
            ),
        )
        cheapest = min(
            range(len(candidates)),
            key=lambda index: (
                candidates[index]["fare_rupiah"],
                -candidates[index]["duration_minutes"],
            ),
        )
        remaining = [index for index in range(len(candidates)) if index not in (fastest, cheapest)]
        ordered_indices = [fastest]
        if remaining:
            balanced = min(
                remaining,
                key=lambda index: candidates[index]["duration_minutes"]
                + candidates[index]["fare_rupiah"] / 300.0,
            )
            ordered_indices.append(balanced)
            remaining.remove(balanced)
        if remaining:
            economical = min(
                remaining,
                key=lambda index: (
                    candidates[index]["fare_rupiah"],
                    candidates[index]["duration_minutes"],
                ),
            )
            ordered_indices.append(economical)
        if cheapest not in ordered_indices:
            ordered_indices.append(cheapest)
        for index in range(len(candidates)):
            if index not in ordered_indices:
                ordered_indices.append(index)

        def display_title(rank, route):
            if rank == 0:
                return "Tercepat / Mahal" if route["fare_rupiah"] == maximum_fare else "Tercepat"
            if rank == 3:
                if route["fare_rupiah"] != minimum_fare:
                    return "Alternatif Rute"
                return "Termurah / Lambat" if route["duration_minutes"] == maximum_duration else "Termurah"
            return self.ROUTE_TITLES[rank]

        ordered = []
        for rank, index in enumerate(ordered_indices[:4]):
            route = candidates[index]
            route["display_name"] = display_title(rank, route)
            route["route_badges"] = self._route_badges(route)
            route["map_geometry"] = self.route_geometry(route)
            ordered.append(route)
        return ordered

    def _schedule_auto_route(self, *_):
        if hasattr(self, "_route_trigger"):
            self._route_generation += 1
            self._route_trigger()

    @staticmethod
    def _minute_of_day(value):
        hhmm = EngineLoader.parse_hhmm(value)
        return hhmm // 100 * 60 + hhmm % 100

    @staticmethod
    def _format_minute_of_day(minutes):
        minutes %= 1440
        return "{:02d}:{:02d}".format(minutes // 60, minutes % 60)

    @staticmethod
    def _distance_km(first, second):
        lat1 = math.radians(first["lat"])
        lat2 = math.radians(second["lat"])
        delta_lat = lat2 - lat1
        delta_lon = math.radians(second["lon"] - first["lon"])
        value = (
            math.sin(delta_lat / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
        )
        return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(value)))

    @staticmethod
    def _project_to_segment(point, start, end):
        mean_lat = math.radians((start["lat"] + end["lat"]) / 2)
        meters_per_degree = 6371000.0 * math.pi / 180.0
        x_scale = meters_per_degree * math.cos(mean_lat)
        start_xy = (start["lon"] * x_scale, start["lat"] * meters_per_degree)
        end_xy = (end["lon"] * x_scale, end["lat"] * meters_per_degree)
        point_xy = (point["lon"] * x_scale, point["lat"] * meters_per_degree)
        dx = end_xy[0] - start_xy[0]
        dy = end_xy[1] - start_xy[1]
        length_squared = dx * dx + dy * dy
        if length_squared == 0:
            fraction = 0.0
        else:
            fraction = max(
                0.0,
                min(
                    1.0,
                    ((point_xy[0] - start_xy[0]) * dx
                     + (point_xy[1] - start_xy[1]) * dy)
                    / length_squared,
                ),
            )
        projected = {
            "lat": start["lat"] + (end["lat"] - start["lat"]) * fraction,
            "lon": start["lon"] + (end["lon"] - start["lon"]) * fraction,
        }
        return projected, fraction

    def _boarding_candidates(self, place):
        point = {"lat": place.lat, "lon": place.lon}
        nearest_stop_distance = min(
            self._distance_km(point, stop) for stop in self.stops
        )
        if nearest_stop_distance <= 0.02:
            return []
        max_boarding_distance_km = min(1.0, nearest_stop_distance)

        catalog = {
            item["route_id"]: item
            for item in self.route_data.get("route_catalog", [])
        }
        matches = []
        seen_edges = set()
        for edge in self.route_data.get("routes", []):
            route_id = edge.get("route_id", "")
            metadata = catalog.get(route_id, {})
            mode = edge.get(
                "mode",
                metadata.get(
                    "mode", self.route_data.get("default_mode", "angkot")
                ),
            )
            if mode not in ("angkot", "damri", "kereta"):
                continue
            geometry_key = "{}>{}".format(edge.get("from"), edge.get("to"))
            has_geometry = (
                len(edge.get("waypoints", [])) >= 2
                or bool(edge.get("geometry_ref"))
                or geometry_key in self.route_data.get(
                    "detailed_geometries", {}
                )
            )
            if not has_geometry:
                continue
            start_stop = self._stop_by_id(edge.get("from", ""))
            end_stop = self._stop_by_id(edge.get("to", ""))
            if start_stop is None or end_stop is None:
                continue
            identity = (route_id, start_stop["id"], end_stop["id"])
            if identity in seen_edges:
                continue
            seen_edges.add(identity)

            coordinates = self._edge_coordinates(edge)
            if len(coordinates) < 3:
                continue
            lengths = [
                self._distance_km(first, second)
                for first, second in zip(coordinates, coordinates[1:])
            ]
            total_length = sum(lengths)
            if total_length <= 1e-6:
                continue

            travelled = 0.0
            closest = None
            for segment_index, (first, second) in enumerate(
                zip(coordinates, coordinates[1:])
            ):
                projected, segment_fraction = self._project_to_segment(
                    point, first, second
                )
                distance = self._distance_km(point, projected)
                if closest is None or distance < closest["distance_km"]:
                    along = travelled + lengths[segment_index] * segment_fraction
                    closest = {
                        "distance_km": distance,
                        "fraction": along / total_length,
                        "segment_index": segment_index,
                        "projected": projected,
                    }
                travelled += lengths[segment_index]
            if closest is None:
                continue

            matches.append({
                "distance_km": closest["distance_km"],
                "fraction": closest["fraction"],
                "segment_index": closest["segment_index"],
                "projected": closest["projected"],
                "coordinates": coordinates,
                "edge": edge,
                "start_stop": start_stop,
                "end_stop": end_stop,
                "mode": mode,
                "metadata": metadata,
            })

        matches.sort(key=lambda item: item["distance_km"])
        if (
            not matches
            or matches[0]["distance_km"] > max_boarding_distance_km
        ):
            return []

        candidates = []
        nearest_distance = matches[0]["distance_km"]
        candidate_distance_limit = min(
            max_boarding_distance_km, nearest_distance + 0.03
        )
        for match in matches:
            if match["distance_km"] > candidate_distance_limit:
                break

            edge = match["edge"]
            points = match["coordinates"]
            segment_index = match["segment_index"]
            projected = match["projected"]
            for toward_start in (True, False):
                fraction = match["fraction"] if toward_start else (
                    1.0 - match["fraction"]
                )
                if fraction <= 0.001:
                    continue
                if toward_start:
                    endpoint = match["start_stop"]
                    partial_coordinates = [projected] + list(
                        reversed(points[:segment_index + 1])
                    )
                else:
                    endpoint = match["end_stop"]
                    partial_coordinates = [projected] + points[
                        segment_index + 1:
                    ]

                route_length = sum(
                    self._distance_km(first, second)
                    for first, second in zip(points, points[1:])
                )
                route_minutes = float(edge.get("minutes", 0))
                route_minutes += route_length * 0.15
                ride_minutes = int(math.ceil(route_minutes * fraction))
                access_walk_minutes = (
                    int(math.ceil(match["distance_km"] * 12))
                    if match["distance_km"] > 0.02 else 0
                )
                headway = int(edge.get(
                    "headway_minutes",
                    match["metadata"].get("headway_minutes", 0),
                ))
                wait_minutes = int(math.ceil(headway / 2.0)) if headway > 0 else 0
                fare_model = edge.get(
                    "fare_model",
                    match["metadata"].get("fare_model", "distance_tiered"),
                )
                edge_fare = int(edge.get(
                    "fare_rupiah",
                    match["metadata"].get("fare_rupiah", 0),
                ))
                color_hex = (
                    edge.get("color_hex")
                    or edge.get("route_color")
                    or match["metadata"].get("route_color")
                    or match["metadata"].get("color_hex")
                    or "#4CAF50"
                )
                candidates.append({
                    "route_id": edge["route_id"],
                    "route_code": (
                        edge.get("route_code")
                        or match["metadata"].get("route_code")
                        or edge["route_id"]
                    ),
                    "route_name": edge.get(
                        "route_name",
                        match["metadata"].get("route_name", edge["route_id"]),
                    ),
                    "color_hex": color_hex,
                    "mode": match["mode"],
                    "fare_model": fare_model,
                    "fare_rupiah": edge_fare,
                    "fraction": fraction,
                    "distance_km": match["distance_km"],
                    "endpoint": endpoint,
                    "ride_minutes": max(1, ride_minutes) if fraction > 0 else 0,
                    "wait_minutes": wait_minutes,
                    "access_walk_minutes": access_walk_minutes,
                    "duration_minutes": (
                        access_walk_minutes + max(1, ride_minutes) + wait_minutes
                    ),
                    "coordinates": partial_coordinates,
                    "from_stop": place.name,
                    "to_stop": endpoint["name"],
                    "origin": point,
                    "projected": projected,
                })
        return candidates

    def _add_boarding_step(self, route, candidate, departure):
        route = dict(route)
        steps = list(route.get("steps", []))
        continues_same_flat_route = (
            candidate["fare_model"] == "flat"
            and bool(steps)
            and steps[0].get("route_id") == candidate["route_id"]
        )
        if candidate["fare_model"] == "flat":
            fare = 0 if continues_same_flat_route else candidate["fare_rupiah"]
        else:
            fare = int(round(candidate["fare_rupiah"] * candidate["fraction"]))
            if candidate["fare_rupiah"] and candidate["fraction"] > 0:
                fare = max(1, fare)

        start_minutes = self._minute_of_day(departure)
        walk_minutes = candidate["access_walk_minutes"]
        boarding_minutes = start_minutes + walk_minutes
        arrival_minutes = boarding_minutes + candidate["ride_minutes"] + candidate[
            "wait_minutes"
        ]
        boarding_step = {
            "route_id": candidate["route_id"],
            "route_code": candidate["route_code"],
            "route_name": candidate["route_name"],
            "color_hex": candidate["color_hex"],
            "mode": candidate["mode"],
            "fare_model": candidate["fare_model"],
            "from": candidate["from_stop"],
            "to": candidate["to_stop"],
            "from_stop": candidate["from_stop"],
            "to_stop": candidate["to_stop"],
            "fare_rupiah": fare,
            "wait_minutes": candidate["wait_minutes"],
            "duration_minutes": (
                candidate["ride_minutes"] + candidate["wait_minutes"]
            ),
            "departure": self._format_minute_of_day(boarding_minutes),
            "arrival": self._format_minute_of_day(arrival_minutes),
            "coordinates": candidate["coordinates"],
        }
        route_steps = [boarding_step] + steps
        if walk_minutes:
            route_steps.insert(0, {
                "route_id": "WALK-BOARDING",
                "route_code": "WALK",
                "route_name": "Jalan kaki ke trayek angkot",
                "color_hex": "#707070",
                "mode": "jalan_kaki",
                "from": candidate["from_stop"],
                "to": "Titik naik " + candidate["route_code"],
                "from_stop": candidate["from_stop"],
                "to_stop": "Titik naik " + candidate["route_code"],
                "fare_rupiah": 0,
                "wait_minutes": 0,
                "duration_minutes": walk_minutes,
                "departure": self._format_minute_of_day(start_minutes),
                "arrival": self._format_minute_of_day(boarding_minutes),
                "coordinates": [
                    candidate["origin"],
                    candidate["projected"],
                ],
            })
        route["steps"] = route_steps
        route["fare_rupiah"] = route.get("fare_rupiah", 0) + fare
        route["duration_minutes"] = (
            route.get("duration_minutes", 0) + candidate["duration_minutes"]
        )
        route["origin_route_walk_minutes"] = walk_minutes
        route["departure"] = self._format_minute_of_day(start_minutes)
        route["arrival"] = self._format_minute_of_day(
            start_minutes + route["duration_minutes"]
        )
        return route

    def _resolve_place(self, place):
        if place.source == "local":
            exact = self._stop_by_id(place.id)
            if exact is not None:
                return exact, 0.0, 0
        place_coordinates = {"lat": place.lat, "lon": place.lon}
        nearest = min(
            self.stops,
            key=lambda stop: self._distance_km(place_coordinates, stop),
        )
        distance = self._distance_km(place_coordinates, nearest)
        if distance > 20:
            raise LocationServiceError(
                "Lokasi {} berjarak {:.1f} km dari jaringan transit TrackSum."
                .format(place.name, distance)
            )
        walk_minutes = int(math.ceil(distance * 12)) if distance > 0.02 else 0
        return nearest, distance, walk_minutes

    def _add_access_steps(
        self, routes, origin, destination, origin_stop, destination_stop,
        origin_walk, destination_walk, user_departure,
    ):
        start_minutes = self._minute_of_day(user_departure)
        network_departure = start_minutes + origin_walk
        for route in routes:
            network_duration = route["duration_minutes"]
            network_arrival = network_departure + network_duration
            steps = list(route.get("steps", []))
            if origin_walk:
                steps.insert(0, {
                    "route_id": "WALK-ORIGIN",
                    "route_code": "WALK",
                    "route_name": "Jalan kaki ke transit",
                    "mode": "jalan_kaki",
                    "color_hex": "#707070",
                    "operator": "Jalan kaki",
                    "from": origin.name,
                    "to": origin_stop["name"],
                    "from_stop": origin.name,
                    "to_stop": origin_stop["name"],
                    "fare_rupiah": 0,
                    "wait_minutes": 0,
                    "duration_minutes": origin_walk,
                    "departure": self._format_minute_of_day(start_minutes),
                    "arrival": self._format_minute_of_day(network_departure),
                    "coordinates": [
                        {"lat": origin.lat, "lon": origin.lon},
                        {"lat": origin_stop["lat"], "lon": origin_stop["lon"]},
                    ],
                })
            if destination_walk:
                steps.append({
                    "route_id": "WALK-DESTINATION",
                    "route_code": "WALK",
                    "route_name": "Jalan kaki ke tujuan",
                    "mode": "jalan_kaki",
                    "color_hex": "#707070",
                    "operator": "Jalan kaki",
                    "from": destination_stop["name"],
                    "to": destination.name,
                    "from_stop": destination_stop["name"],
                    "to_stop": destination.name,
                    "fare_rupiah": 0,
                    "wait_minutes": 0,
                    "duration_minutes": destination_walk,
                    "departure": self._format_minute_of_day(network_arrival),
                    "arrival": self._format_minute_of_day(
                        network_arrival + destination_walk
                    ),
                    "coordinates": [
                        {"lat": destination_stop["lat"], "lon": destination_stop["lon"]},
                        {"lat": destination.lat, "lon": destination.lon},
                    ],
                })
            route["steps"] = steps
            route["departure"] = self._format_minute_of_day(start_minutes)
            route["duration_minutes"] = (
                origin_walk + network_duration + destination_walk
            )
            route["arrival"] = self._format_minute_of_day(
                start_minutes + route["duration_minutes"]
            )
        return routes

    def _start_route_search(self, _dt=0):
        if self.engine is None:
            self.route_status.text = getattr(
                self, "engine_error", "Library native tidak ditemukan."
            )
            return
        if self.start_place is None or self.goal_place is None:
            self.route_status.text = "Pilih titik awal dan tujuan terlebih dahulu."
            return

        self._route_generation += 1
        generation = self._route_generation
        try:
            departure = self.get_text(self.time_field)
            start_minutes = self._minute_of_day(departure)
            fallback_origin_stop, fallback_origin_distance, fallback_origin_walk = (
                self._resolve_place(self.start_place)
            )
            boarding_candidates = self._boarding_candidates(self.start_place)
            if boarding_candidates:
                origin_stop = boarding_candidates[0]["endpoint"]
                origin_distance = boarding_candidates[0]["distance_km"]
                origin_walk = 0
            else:
                origin_stop = fallback_origin_stop
                origin_distance = fallback_origin_distance
                origin_walk = fallback_origin_walk
            destination_stop, destination_distance, destination_walk = (
                self._resolve_place(self.goal_place)
            )
        except (LocationServiceError, ValueError) as exc:
            self.route_status.text = str(exc)
            return

        network_departure = self._format_minute_of_day(start_minutes + origin_walk)
        self.route_status.text = "Mencari rute transit..."

        def find_routes():
            with self._engine_lock:
                if not boarding_candidates:
                    return self.engine.find_routes(
                        origin_stop["id"],
                        destination_stop["id"],
                        network_departure,
                    ), False, origin_stop, origin_distance, origin_walk

                matched_routes = []
                query_cache = {}
                for candidate in boarding_candidates:
                    candidate_departure = self._format_minute_of_day(
                        start_minutes + candidate["duration_minutes"]
                    )
                    query = (
                        candidate["endpoint"]["id"],
                        candidate_departure,
                    )
                    if query not in query_cache:
                        query_cache[query] = self.engine.find_routes(
                            candidate["endpoint"]["id"],
                            destination_stop["id"],
                            candidate_departure,
                        )
                    for route in query_cache[query]:
                        matched_routes.append(self._add_boarding_step(
                            route, candidate, departure
                        ))

                unique_routes = []
                seen = set()
                for route in matched_routes:
                    signature = tuple(
                        (
                            step.get("route_id"),
                            step.get("from_stop") or step.get("from"),
                            step.get("to_stop") or step.get("to"),
                        )
                        for step in route.get("steps", [])
                    )
                    if signature not in seen:
                        seen.add(signature)
                        unique_routes.append(route)
                if unique_routes:
                    return (
                        unique_routes,
                        True,
                        origin_stop,
                        origin_distance,
                        origin_walk,
                    )

                fallback_departure = self._format_minute_of_day(
                    start_minutes + fallback_origin_walk
                )
                return (
                    self.engine.find_routes(
                        fallback_origin_stop["id"],
                        destination_stop["id"],
                        fallback_departure,
                    ),
                    False,
                    fallback_origin_stop,
                    fallback_origin_distance,
                    fallback_origin_walk,
                )

        future = self.executor.submit(find_routes)

        def complete(done):
            def update(_dt):
                if generation != self._route_generation:
                    return
                try:
                    (
                        routes,
                        used_onboard_start,
                        resolved_origin_stop,
                        resolved_origin_distance,
                        resolved_origin_walk,
                    ) = done.result()
                    routes = self._add_access_steps(
                        routes,
                        self.start_place,
                        self.goal_place,
                        resolved_origin_stop,
                        destination_stop,
                        resolved_origin_walk,
                        destination_walk,
                        departure,
                    )
                    routes = self.order_routes(routes)
                except Exception as exc:
                    self.route_status.text = "Pencarian rute gagal: {}".format(exc)
                    self._clear_route_options()
                    return
                self.routes = routes
                self.route_list.clear_widgets()
                self.route_cards = []
                if not routes:
                    self.route_status.text = "Tidak ada rute transit yang tersedia."
                    self.map_panel.clear_route()
                    return
                if used_onboard_start:
                    walk_minutes = routes[0].get(
                        "origin_route_walk_minutes", 0
                    )
                    self.route_status.text = (
                        "Jalan kaki sekitar {} mnt ke trayek, lalu naik dari "
                        "posisi terdekat. Waktu tempuh dihitung dari sana."
                        .format(walk_minutes)
                        if walk_minutes else
                        "Titik awal cocok dengan trayek angkot terdekat; "
                        "waktu tempuh dihitung dari posisi naik."
                    )
                    if destination_distance > 0.02:
                        self.route_status.text += (
                            " Jalan kaki ke tujuan sekitar {} mnt."
                            .format(destination_walk)
                        )
                elif (
                    resolved_origin_distance > 0.02
                    or destination_distance > 0.02
                ):
                    self.route_status.text = (
                        "Akses menggunakan halte terdekat; jalan kaki sekitar {} + {} mnt."
                        .format(resolved_origin_walk, destination_walk)
                    )
                elif used_onboard_start:
                    self.route_status.text = (
                        "Titik awal cocok dengan trayek angkot terdekat; "
                        "waktu tempuh dihitung dari posisi naik."
                    )
                else:
                    self.route_status.text = "Rute diperbarui otomatis."
                for index, route in enumerate(routes[:4]):
                    color = self.ROUTE_COLORS[index % len(self.ROUTE_COLORS)]
                    card = RouteOptionCard(
                        route,
                        color,
                        on_select=lambda i=index: self.select_route(i),
                    )
                    self.route_cards.append(card)
                    self.route_list.add_widget(card)
                self.select_route(0)

            Clock.schedule_once(update, 0)

        future.add_done_callback(complete)

    def _clear_route_options(self):
        self.routes = []
        self.route_cards = []
        self.route_list.clear_widgets()
        self.map_panel.clear_route()

    def search_routes(self):
        self._schedule_auto_route()

    def select_route(self, index):
        if not hasattr(self, "routes") or index >= len(self.routes):
            return
        route = self.routes[index]
        start = {"lat": self.start_place.lat, "lon": self.start_place.lon}
        goal = {"lat": self.goal_place.lat, "lon": self.goal_place.lon}
        self.map_panel.show_locations(start, goal)
        polyline = route.get("map_geometry") or route.get("polyline", [])
        color = self.ROUTE_COLORS[index % len(self.ROUTE_COLORS)]
        self.map_panel.show_route(polyline, color, route.get("map_segments"))
        self.selected_route = route
        self.selected_route_index = index
        for card_index, card in enumerate(self.route_cards):
            card.set_selected(card_index == index)

    def open_report_dialog(self):
        content = BoxLayout(orientation="vertical", spacing=dp(10), padding=dp(16))
        kind = Spinner(
            text="Tarif",
            values=("Tarif", "Kondisi Jalan / Macet"),
            size_hint_y=None,
            height=dp(44),
        )
        route = TextInput(
            text=" / ".join(
                badge["route_id"]
                for badge in getattr(self, "selected_route", {}).get(
                    "route_badges", []
                )
            ),
            hint_text="Kode trayek",
            multiline=False,
            size_hint_y=None,
            height=dp(42),
        )
        text = TextInput(
            hint_text="Jelaskan perubahan tarif atau kondisi jalan",
            size_hint_y=None,
            height=dp(90),
        )
        photo = TextInput(
            hint_text="Path lengkap foto JPG/JPEG bukti (EXIF GPS wajib)",
            multiline=False,
            size_hint_y=None,
            height=dp(42),
        )
        content.add_widget(Label(
            text="Bukti foto wajib memiliki GPS dan waktu pengambilan.",
            color=PALETTE["muted"],
            size_hint_y=None,
            height=dp(28),
        ))
        for widget in (kind, route, text, photo):
            content.add_widget(widget)

        popup = Popup(
            title="Lapor Tarif / Kondisi Jalan",
            content=content,
            size_hint=(0.05, 0.05),
            opacity=0,
        )
        submit = TrackActionButton(
            text="Validasi & Kirim",
            size_hint_y=None,
            height=dp(44),
        )

        def submit_report(*_):
            try:
                save_report(
                    {"kind": kind.text, "route": route.text, "text": text.text},
                    photo.text,
                    ROOT / "data" / "crowdsource_reports.json",
                )
                popup.dismiss()
                self.show_popup(
                    "Laporan tersimpan",
                    "Foto berhasil divalidasi melalui metadata EXIF.",
                )
            except Exception as exc:
                self.show_popup("Validasi gagal", str(exc))

        submit.bind(on_press=submit_report)
        content.add_widget(submit)
        popup.open()
        Animation(
            size_hint_x=0.62,
            size_hint_y=0.72,
            opacity=1,
            duration=0.22,
            t="out_cubic",
        ).start(popup)

    def show_popup(self, title, message):
        content = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(12))
        content.add_widget(Label(text=message, color=PALETTE["ink"]))
        popup = Popup(
            title=title,
            content=content,
            size_hint=(0.05, 0.05),
            opacity=0,
        )
        close = TrackActionButton(text="Tutup", size_hint_y=None, height=dp(44))
        close.bind(on_press=lambda *_: popup.dismiss())
        content.add_widget(close)
        popup.open()
        Animation(
            size_hint_x=0.62,
            size_hint_y=0.38,
            opacity=1,
            duration=0.2,
            t="out_cubic",
        ).start(popup)


if __name__ == "__main__":
    TrackSumApp().run()
