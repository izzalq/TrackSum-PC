#include "graph_types.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <queue>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace std;
namespace tracks {

struct Label {
    int stop;
    double cost_minutes;
    double cost_fare;
    string last_route_id;
    vector<int> nodes;
    vector<const Edge*> edges;
    bool active = true;
};

using PathKey = pair<vector<int>, vector<string>>;

static PathKey path_key(const Label& label) {
    vector<string> route_ids;
    route_ids.reserve(label.edges.size());
    for (const Edge* edge : label.edges) route_ids.push_back(edge->route_id);
    return {label.nodes, route_ids};
}

static double haversine_km(double lat1, double lon1, double lat2, double lon2) {
    constexpr double pi = 3.14159265358979323846;
    constexpr double earth_km = 6371.0;
    double dlat = (lat2 - lat1) * pi / 180.0;
    double dlon = (lon2 - lon1) * pi / 180.0;
    double a = sin(dlat / 2.0) * sin(dlat / 2.0)
        + cos(lat1 * pi / 180.0) * cos(lat2 * pi / 180.0)
        * sin(dlon / 2.0) * sin(dlon / 2.0);
    return earth_km * 2.0 * atan2(sqrt(a), sqrt(max(0.0, 1.0 - a)));
}

static int count_transfers(const Label& label) {
    int transfers = 0;
    string prev;
    for (const Edge* edge : label.edges) {
        if (!prev.empty() && edge->route_id != prev) ++transfers;
        prev = edge->route_id;
    }
    return transfers;
}

static bool pareto_dominates(const Label& a, const Label& b) {
    if (a.last_route_id != b.last_route_id) return false;
    if (a.cost_minutes > b.cost_minutes + 1e-9 || a.cost_fare > b.cost_fare + 1e-9) {
        return false;
    }
    if (a.cost_minutes < b.cost_minutes - 1e-9 || a.cost_fare < b.cost_fare - 1e-9) {
        return true;
    }
    return count_transfers(a) <= count_transfers(b) && a.edges.size() <= b.edges.size();
}

static double edge_fare(const Edge& edge, const string& last_route_id) {
    if (edge.fare_model == "flat" && edge.route_id == last_route_id) return 0.0;
    return edge.fare_rupiah;
}

static double edge_wait_minutes(
    const Edge& edge, const string& last_route_id, int departure_hhmm,
    double elapsed_minutes) {
    const double departure_minutes =
        departure_hhmm / 100 * 60 + departure_hhmm % 100;
    const double current_time = departure_minutes + elapsed_minutes;
    if (!edge.departure_minutes.empty()) {
        double next_departure = numeric_limits<double>::infinity();
        const double day_start = floor(current_time / 1440.0) * 1440.0;
        for (int scheduled : edge.departure_minutes) {
            double candidate = day_start + scheduled;
            if (candidate + 1e-9 < current_time) candidate += 1440.0;
            next_departure = min(next_departure, candidate);
        }
        return next_departure - current_time;
    }
    if (edge.route_id == last_route_id) return 0.0;
    if (edge.headway_minutes > 0) return edge.headway_minutes / 2.0;
    return 0.0;
}

static double edge_travel_minutes(
    const Edge& edge, const Graph& graph, int from, int departure_hhmm,
    const string& last_route_id, double elapsed_minutes) {
    double road_adjustment = 0.0;
    if (edge.mode != "kereta" && edge.mode != "jalan_kaki") {
        road_adjustment = haversine_km(
            graph.stops[from].lat, graph.stops[from].lon,
            graph.stops[edge.to].lat, graph.stops[edge.to].lon) * 0.15;
    }
    return edge_wait_minutes(edge, last_route_id, departure_hhmm, elapsed_minutes)
        + edge.base_minutes + road_adjustment;
}

static string json_escape(const string& value) {
    ostringstream out;
    for (unsigned char c : value) {
        switch (c) {
        case '"': out << "\\\""; break;
        case '\\': out << "\\\\"; break;
        case '\n': out << "\\n"; break;
        case '\r': out << "\\r"; break;
        case '\t': out << "\\t"; break;
        default:
            if (c < 0x20) out << "\\u" << hex << static_cast<int>(c) << dec;
            else out << c;
        }
    }
    return out.str();
}

static vector<Label> pareto_labels(
    const Graph& graph, int start, int goal, int departure_hhmm) {
    vector<Label> labels;
    vector<vector<size_t>> frontier(graph.stops.size());
    priority_queue<pair<double, size_t>, vector<pair<double, size_t>>,
        greater<pair<double, size_t>>> pending;
    Label initial{start, 0.0, 0.0, "", {start}, {}};
    labels.push_back(initial);
    frontier[start].push_back(0);
    pending.push({0.0, 0});

    vector<Label> all_goal;
    while (!pending.empty()) {
        auto [_, label_index] = pending.top();
        pending.pop();
        if (!labels[label_index].active) continue;
        const Label label = labels[label_index];
        const int u = label.stop;
        if (u == goal) {
            all_goal.push_back(label);
            continue;
        }

        for (const Edge& edge : graph.adjacency[u]) {
            if (find(label.nodes.begin(), label.nodes.end(), edge.to) != label.nodes.end()) {
                continue;
            }
            double minutes = edge_travel_minutes(
                edge, graph, u, departure_hhmm, label.last_route_id,
                label.cost_minutes);
            double fare = edge_fare(edge, label.last_route_id);
            Label next{edge.to,
                label.cost_minutes + minutes,
                label.cost_fare + fare,
                edge.route_id,
                label.nodes,
                label.edges};
            next.nodes.push_back(edge.to);
            next.edges.push_back(&edge);

            bool dominated = false;
            for (size_t existing_index : frontier[edge.to]) {
                const Label& existing = labels[existing_index];
                if (existing.active && pareto_dominates(existing, next)) {
                    dominated = true;
                    break;
                }
            }
            if (dominated) continue;

            for (size_t existing_index : frontier[edge.to]) {
                Label& existing = labels[existing_index];
                if (existing.active && pareto_dominates(next, existing)) {
                    existing.active = false;
                }
            }
            size_t next_index = labels.size();
            labels.push_back(std::move(next));
            frontier[edge.to].push_back(next_index);
            pending.push({
                labels[next_index].cost_minutes + labels[next_index].cost_fare / 100.0,
                next_index
            });
        }
    }
    return all_goal;
}

static string format_time(int hhmm, int minutes) {
    int total = hhmm / 100 * 60 + hhmm % 100 + minutes;
    total = (total % 1440 + 1440) % 1440;
    char out[6];
    snprintf(out, sizeof(out), "%02d:%02d", total / 60, total % 60);
    return out;
}

string find_routes_json(const Graph& graph, const string& start_id,
                             const string& goal_id, int departure_hhmm) {
    auto start_it = graph.stop_index.find(start_id);
    auto goal_it = graph.stop_index.find(goal_id);
    if (start_it == graph.stop_index.end() || goal_it == graph.stop_index.end()) {
        return "{\"error\":\"Titik awal atau tujuan tidak ditemukan\",\"routes\":[]}";
    }

    vector<Label> raw_routes =
        pareto_labels(graph, start_it->second, goal_it->second, departure_hhmm);
    sort(raw_routes.begin(), raw_routes.end(), [](const Label& a, const Label& b) {
        int da = static_cast<int>(ceil(a.cost_minutes));
        int db = static_cast<int>(ceil(b.cost_minutes));
        if (da != db) return da < db;
        int fa = static_cast<int>(round(a.cost_fare));
        int fb = static_cast<int>(round(b.cost_fare));
        if (fa != fb) return fa < fb;
        int ta = count_transfers(a);
        int tb = count_transfers(b);
        if (ta != tb) return ta < tb;
        if (a.edges.size() != b.edges.size()) return a.edges.size() < b.edges.size();
        return a.cost_minutes < b.cost_minutes;
    });

    set<PathKey> selected_path_keys;
    raw_routes.erase(remove_if(raw_routes.begin(), raw_routes.end(), [&selected_path_keys](const Label& route) {
        return !selected_path_keys.insert(path_key(route)).second;
    }), raw_routes.end());

    // Keep only non-strictly-dominated Pareto-optimal routes in displayed (duration, fare).
    vector<Label> routes;
    for (const Label& candidate : raw_routes) {
        int dur_c = static_cast<int>(ceil(candidate.cost_minutes));
        int fare_c = static_cast<int>(round(candidate.cost_fare));
        bool strictly_dominated = false;
        for (const Label& other : raw_routes) {
            int dur_o = static_cast<int>(ceil(other.cost_minutes));
            int fare_o = static_cast<int>(round(other.cost_fare));
            if (dur_o <= dur_c && fare_o <= fare_c && (dur_o < dur_c || fare_o < fare_c)) {
                strictly_dominated = true;
                break;
            }
        }
        if (!strictly_dominated) {
            routes.push_back(candidate);
        }
    }

    vector<Label> selected;
    auto add_best = [&selected, &routes](auto score) {
        const Label* best = nullptr;
        double best_score = numeric_limits<double>::infinity();
        for (const Label& candidate : routes) {
            bool already_selected = false;
            for (const Label& choice : selected) {
                if (path_key(candidate) == path_key(choice)) {
                    already_selected = true;
                    break;
                }
            }
            if (already_selected) continue;
            double value = score(candidate);
            if (value < best_score) {
                best_score = value;
                best = &candidate;
            }
        }
        if (best) selected.push_back(*best);
    };

    add_best([](const Label& route) {
        return route.cost_minutes + route.cost_fare * 1e-6 + count_transfers(route) * 1e-4;
    });
    add_best([](const Label& route) {
        return route.cost_minutes + route.cost_fare / 250.0 + count_transfers(route) * 0.5;
    });
    add_best([](const Label& route) {
        return route.cost_fare + route.cost_minutes * 20.0 + count_transfers(route) * 50.0;
    });
    add_best([](const Label& route) {
        return route.cost_fare + route.cost_minutes * 0.01 + count_transfers(route) * 0.5;
    });

    sort(selected.begin(), selected.end(), [](const Label& a, const Label& b) {
        int da = static_cast<int>(ceil(a.cost_minutes));
        int db = static_cast<int>(ceil(b.cost_minutes));
        if (da != db) return da < db;
        int fa = static_cast<int>(round(a.cost_fare));
        int fb = static_cast<int>(round(b.cost_fare));
        if (fa != fb) return fa < fb;
        return count_transfers(a) < count_transfers(b);
    });

    int min_duration = numeric_limits<int>::max();
    int max_duration = 0;
    int min_fare = numeric_limits<int>::max();
    int max_fare = 0;
    for (const Label& r : selected) {
        int d = static_cast<int>(ceil(r.cost_minutes));
        int f = static_cast<int>(round(r.cost_fare));
        min_duration = min(min_duration, d);
        max_duration = max(max_duration, d);
        min_fare = min(min_fare, f);
        max_fare = max(max_fare, f);
    }

    ostringstream out;
    out << "{\"routes\":[";
    for (size_t i = 0; i < selected.size(); ++i) {
        const Label& route = selected[i];
        int duration = static_cast<int>(ceil(route.cost_minutes));
        int fare = static_cast<int>(round(route.cost_fare));
        if (fare == 0 && !route.edges.empty()) {
            for (const Edge* edge : route.edges) fare += static_cast<int>(edge->fare_rupiah);
        }

        string label_name;
        if (selected.size() == 1) {
            label_name = "Rute Terbaik";
        } else if (i == 0) {
            label_name = (fare == max_fare && max_fare > min_fare) ? "Paling Cepat / Mahal" : "Paling Cepat";
        } else if (i + 1 == selected.size()) {
            label_name = (duration == max_duration && max_duration > min_duration) ? "Paling Murah / Lambat" : "Paling Murah";
        } else {
            label_name = (i == 1) ? "Cepat & Seimbang" : "Hemat & Santai";
        }

        if (i > 0) out << ",";
        out << "{";
        out << "\"id\":\"route-" << i + 1 << "\",";
        out << "\"name\":\"" << json_escape(label_name) << "\",";
        out << "\"duration_minutes\":" << duration << ",";
        out << "\"departure\":\"" << format_time(departure_hhmm, 0) << "\",";
        out << "\"arrival\":\"" << format_time(departure_hhmm, duration) << "\",";
        out << "\"fare_rupiah\":" << fare << ",";
        out << "\"polyline\":[";
        for (size_t n = 0; n < route.nodes.size(); ++n) {
            if (n > 0) out << ",";
            const Stop& stop = graph.stops[route.nodes[n]];
            out << "{\"lat\":" << stop.lat << ",\"lon\":" << stop.lon << ",\"name\":\""
                << json_escape(stop.name) << "\"}";
        }
        out << "],\"steps\":[";
        double elapsed = 0.0;
        int prev_end_min = 0;
        string last_route_id;
        size_t e = 0;
        while (e < route.edges.size()) {
            const size_t segment_start = e;
            const Edge* first_edge = route.edges[e];
            const string segment_route_id = first_edge->route_id;
            const double segment_elapsed_start = elapsed;
            double segment_wait = 0.0;
            double segment_fare = 0.0;

            while (e < route.edges.size()
                && route.edges[e]->route_id == segment_route_id) {
                const Edge* edge = route.edges[e];
                const double wait = edge_wait_minutes(
                    *edge, last_route_id, departure_hhmm, elapsed);
                const double edge_duration = edge_travel_minutes(
                    *edge, graph, route.nodes[e], departure_hhmm,
                    last_route_id, elapsed);
                if (edge->route_id != last_route_id) {
                    segment_wait += wait;
                }
                segment_fare += edge_fare(*edge, last_route_id);
                elapsed += edge_duration;
                last_route_id = edge->route_id;
                ++e;
            }

            const int step_end_min = static_cast<int>(ceil(elapsed));
            const int step_duration = max(0, step_end_min - prev_end_min);
            const int step_wait = min(step_duration, max(0, static_cast<int>(ceil(segment_elapsed_start + segment_wait)) - prev_end_min));
            const string from_stop = graph.stops[route.nodes[segment_start]].name;
            const string to_stop = graph.stops[route.nodes[e]].name;
            if (segment_start > 0) out << ",";
            out << "{\"route_id\":\"" << json_escape(first_edge->route_id) << "\","
                << "\"route_code\":\"" << json_escape(first_edge->route_code) << "\","
                << "\"route_name\":\"" << json_escape(first_edge->route_name) << "\","
                << "\"color_hex\":\"" << json_escape(first_edge->color_hex) << "\","
                << "\"mode\":\"" << json_escape(first_edge->mode) << "\","
                << "\"operator\":\"" << json_escape(first_edge->operator_name) << "\","
                << "\"fare_model\":\"" << json_escape(first_edge->fare_model) << "\","
                << "\"from\":\"" << json_escape(from_stop) << "\","
                << "\"to\":\"" << json_escape(to_stop) << "\","
                << "\"from_stop\":\"" << json_escape(from_stop) << "\","
                << "\"to_stop\":\"" << json_escape(to_stop) << "\","
                << "\"fare_rupiah\":" << static_cast<int>(round(segment_fare)) << ","
                << "\"wait_minutes\":" << step_wait << ","
                << "\"duration_minutes\":" << step_duration << ","
                << "\"departure\":\""
                << format_time(departure_hhmm, prev_end_min + step_wait) << "\","
                << "\"arrival\":\""
                << format_time(departure_hhmm, step_end_min)
                << "\"}";
            prev_end_min = step_end_min;
        }
        out << "]";
        out << "}";
    }
    out << "]}";
    return out.str();
}

} // namespace tracks
