"""Find nearby clinics and hospitals using public OpenStreetMap services."""

from __future__ import annotations

import math
from typing import Any

import requests


_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
_OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
_USER_AGENT = "CarepathPersonalHealthDemo/1.0 (local health finder)"


def _valid_coordinates(latitude: float, longitude: float) -> bool:
    return (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    )


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_km = 6371.0088
    lat1_rad, lat2_rad = math.radians(lat1), math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * earth_radius_km * math.asin(math.sqrt(min(1.0, haversine)))


def _resolve_coordinates(
    location: str | None, latitude: float | None, longitude: float | None
) -> tuple[float, float, str]:
    if (latitude is None) != (longitude is None):
        raise ValueError("Enter both latitude and longitude, or neither.")
    if latitude is not None and longitude is not None:
        if not _valid_coordinates(latitude, longitude):
            raise ValueError("Latitude must be -90 to 90 and longitude -180 to 180.")
        return latitude, longitude, "coordinates provided"

    query = (location or "").strip()
    if not query:
        raise ValueError("Enter a city/address or provide both coordinates.")
    try:
        response = requests.get(
            _NOMINATIM_URL,
            params={"q": query, "format": "jsonv2", "limit": 1},
            headers={"User-Agent": _USER_AGENT},
            timeout=15,
        )
        response.raise_for_status()
        results = response.json()
    except (requests.RequestException, ValueError) as error:
        raise RuntimeError(
            "Could not look up that location using OpenStreetMap. Check your "
            "connection and try a more specific city or address."
        ) from error
    if not results:
        raise ValueError("No matching location was found. Try a more specific place.")
    try:
        resolved_latitude = float(results[0]["lat"])
        resolved_longitude = float(results[0]["lon"])
        display_name = str(results[0].get("display_name", query))
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError("The location service returned invalid coordinates.") from error
    if not _valid_coordinates(resolved_latitude, resolved_longitude):
        raise RuntimeError("The location service returned coordinates outside valid ranges.")
    return resolved_latitude, resolved_longitude, display_name


def find_nearby_clinics(
    location: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    radius_m: int = 10_000,
    limit: int = 15,
) -> dict[str, Any]:
    """Find nearby medical facilities from OSM after explicit caller invocation."""
    if radius_m < 100 or radius_m > 50_000:
        raise ValueError("Search radius must be between 100 and 50,000 metres.")
    if limit <= 0 or limit > 50:
        raise ValueError("Result limit must be between 1 and 50.")
    center_lat, center_lon, resolved_location = _resolve_coordinates(
        location, latitude, longitude
    )
    query = (
        "[out:json][timeout:20];("
        f'node(around:{radius_m},{center_lat},{center_lon})["amenity"~"hospital|clinic|doctors"];'
        f'way(around:{radius_m},{center_lat},{center_lon})["amenity"~"hospital|clinic|doctors"];'
        f'relation(around:{radius_m},{center_lat},{center_lon})["amenity"~"hospital|clinic|doctors"];'
        f'node(around:{radius_m},{center_lat},{center_lon})["healthcare"~"hospital|clinic|doctor"];'
        f'way(around:{radius_m},{center_lat},{center_lon})["healthcare"~"hospital|clinic|doctor"];'
        ");out center tags;"
    )
    failures: list[str] = []
    elements: list[dict[str, Any]] | None = None
    for endpoint in _OVERPASS_URLS:
        try:
            response = requests.get(
                endpoint,
                params={"data": query},
                headers={"User-Agent": _USER_AGENT},
                timeout=(4, 12),
            )
            response.raise_for_status()
            payload = response.json()
            elements = payload["elements"]
            if not isinstance(elements, list):
                raise ValueError("The facility service returned invalid results.")
            break
        except requests.Timeout:
            failures.append("request timed out")
        except requests.HTTPError as error:
            status_code = error.response.status_code if error.response is not None else None
            failures.append(f"HTTP {status_code}" if status_code else "HTTP error")
        except (requests.RequestException, ValueError, KeyError, TypeError):
            failures.append("invalid or unavailable response")

    if elements is None:
        failure_summary = "; ".join(failures)
        raise RuntimeError(
            "OpenStreetMap's public facility service is busy or unreachable "
            f"({failure_summary}). Please wait and try again. For emergencies, "
            "contact local emergency services directly."
        )

    facilities: list[dict[str, Any]] = []
    for element in elements:
        tags = element.get("tags", {})
        center = element.get("center", {})
        facility_lat = element.get("lat", center.get("lat"))
        facility_lon = element.get("lon", center.get("lon"))
        try:
            facility_lat, facility_lon = float(facility_lat), float(facility_lon)
        except (TypeError, ValueError):
            continue
        if not _valid_coordinates(facility_lat, facility_lon):
            continue
        facilities.append(
            {
                "name": tags.get("name", "Unnamed medical facility"),
                "type": tags.get("amenity", tags.get("healthcare", "medical facility")),
                "address": ", ".join(
                    part
                    for part in (
                        tags.get("addr:street"),
                        tags.get("addr:housenumber"),
                        tags.get("addr:city"),
                    )
                    if part
                ),
                "latitude": facility_lat,
                "longitude": facility_lon,
                "distance_km": _distance_km(
                    center_lat, center_lon, facility_lat, facility_lon
                ),
            }
        )
    facilities.sort(key=lambda facility: facility["distance_km"])
    return {
        "location": resolved_location,
        "latitude": center_lat,
        "longitude": center_lon,
        "facilities": facilities[:limit],
    }
