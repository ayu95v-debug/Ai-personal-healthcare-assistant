import requests
import pytest

from backend.doctor_finder import find_nearby_clinics


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_nearby_facilities_are_sorted_by_distance(monkeypatch):
    monkeypatch.setattr(
        "backend.doctor_finder.requests.get",
        lambda *_args, **_kwargs: FakeResponse(
            {
                "elements": [
                    {
                        "type": "node",
                        "lat": 40.01,
                        "lon": -73.0,
                        "tags": {"amenity": "clinic", "name": "Far Clinic"},
                    },
                    {
                        "type": "node",
                        "lat": 40.001,
                        "lon": -73.0,
                        "tags": {"amenity": "hospital", "name": "Near Hospital"},
                    },
                ]
            }
        ),
    )

    results = find_nearby_clinics(latitude=40.0, longitude=-73.0)

    assert results["facilities"][0]["name"] == "Near Hospital"
    assert results["facilities"][0]["distance_km"] < results["facilities"][1]["distance_km"]


def test_nearby_facilities_retry_on_a_backup_service(monkeypatch):
    responses = iter(
        [
            requests.Timeout("primary service timed out"),
            FakeResponse({"elements": []}),
        ]
    )
    requested_urls = []

    def fake_get(url, **_kwargs):
        requested_urls.append(url)
        result = next(responses)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("backend.doctor_finder.requests.get", fake_get)

    results = find_nearby_clinics(latitude=40.0, longitude=-73.0)

    assert results["facilities"] == []
    assert len(requested_urls) == 2
    assert requested_urls[0] != requested_urls[1]


def test_nearby_facilities_explain_when_all_services_are_unavailable(monkeypatch):
    def timeout(*_args, **_kwargs):
        raise requests.Timeout()

    monkeypatch.setattr("backend.doctor_finder.requests.get", timeout)

    with pytest.raises(RuntimeError, match="busy or unreachable.*timed out"):
        find_nearby_clinics(latitude=40.0, longitude=-73.0)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"latitude": 100, "longitude": 0}, "Latitude"),
        ({"latitude": 10}, "both latitude"),
        ({"latitude": 10, "longitude": 20, "radius_m": 10}, "radius"),
    ],
)
def test_doctor_finder_rejects_invalid_search_input(kwargs, message):
    with pytest.raises(ValueError, match=message):
        find_nearby_clinics(**kwargs)
