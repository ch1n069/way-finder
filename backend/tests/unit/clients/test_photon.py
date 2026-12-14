import warnings

import pytest

from planner.clients.http import UpstreamError
from planner.clients.photon import FETCH_LIMIT, RESULT_LIMIT, PhotonClient, parse_places
from planner.domain.models import Place
from tests.conftest import StubSession, json_response
from tests.fixtures import PHOTON_PARIS as RECORDED


def feature(lat=1.0, lon=2.0, **properties):
    return {"properties": properties, "geometry": {"coordinates": [lon, lat]}}


def client(*responses):
    session = StubSession(*responses)
    return PhotonClient(session, base_url="https://photon.test"), session


class TestParse:
    def test_recorded_search_gives_the_first_five_distinct_places(self):
        places = parse_places(RECORDED)

        assert [place.label for place in places] == [
            "Paris, Île-de-France, France",
            "Paris, Lamar, Texas, United States",
            "Paris, Bourbon, Kentucky, United States",
            "Paris, Logan, Arkansas, United States",
            "Paris, Edgar, Illinois, United States",
        ]

    def test_coordinates_are_swapped_from_geojson_order(self):
        paris_texas = parse_places(RECORDED)[1]

        assert paris_texas == Place("Paris, Lamar, Texas, United States", 33.6617962, -95.555513)

    def test_a_place_listed_twice_keeps_its_first_entry(self):
        # Photon lists Paris, France as the city and again as its boundary (with "city": "Paris").
        paris = parse_places(RECORDED)[0]

        assert (paris.lat, paris.lon) == (48.8534951, 2.3483915)

    def test_address_label_has_house_number_and_street(self):
        body = {
            "features": [
                feature(
                    name="White House",
                    housenumber="1600",
                    street="Pennsylvania Avenue Northwest",
                    city="Washington",
                    state="District of Columbia",
                    country="United States",
                )
            ]
        }

        assert parse_places(body)[0].label == (
            "White House, 1600 Pennsylvania Avenue Northwest, Washington, District of Columbia, "
            "United States"
        )

    def test_same_named_places_in_one_state_stay_apart_by_county(self):
        body = {
            "features": [
                feature(
                    39.86, -83.07, name="Jackson Township", county="Franklin County", state="Ohio"
                ),
                feature(40.22, -84.76, name="Jackson Township", county="Darke", state="Ohio"),
            ]
        }

        assert [place.label for place in parse_places(body)] == [
            "Jackson Township, Franklin County, Ohio",
            "Jackson Township, Darke, Ohio",
        ]

    def test_results_with_nothing_to_show_are_skipped(self):
        body = {"features": [feature(), feature(name="Nairobi", country="Kenya")]}

        assert [place.label for place in parse_places(body)] == ["Nairobi, Kenya"]

    def test_no_match_is_an_empty_list(self):
        assert parse_places({"type": "FeatureCollection", "features": []}) == []

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param({}, id="no-features"),
            pytest.param({"features": [{"properties": {"name": "X"}}]}, id="no-geometry"),
            pytest.param({"features": [feature(name="X") | {"geometry": {}}]}, id="no-coordinates"),
            pytest.param([], id="not-an-object"),
        ],
    )
    def test_unusable_answers_are_upstream_errors(self, body):
        with pytest.raises(UpstreamError):
            parse_places(body)


class TestSearch:
    def test_request(self):
        photon, session = client(json_response(RECORDED))

        photon.search("paris")

        (request,) = session.requests
        assert request["url"] == "https://photon.test/api"
        assert request["params"] == {"q": "paris", "limit": str(FETCH_LIMIT), "lang": "en"}

    def test_returns_at_most_five_places(self):
        photon, _ = client(json_response(RECORDED))

        assert len(photon.search("paris")) == RESULT_LIMIT

    def test_extra_whitespace_is_removed_from_the_query(self):
        photon, session = client(json_response(RECORDED))

        photon.search("  paris \n texas ")

        assert session.requests[0]["params"]["q"] == "paris texas"

    @pytest.mark.parametrize("query", ["", "   ", "p", " p "])
    def test_too_short_a_query_makes_no_request(self, query):
        photon, session = client()

        assert photon.search(query) == []
        assert session.requests == []

    def test_photon_failure_is_an_upstream_error(self):
        photon, _ = client(json_response({"message": "busy"}, status=503))

        with pytest.raises(UpstreamError, match="Photon: HTTP 503: busy"):
            photon.search("paris")


class TestCache:
    def test_a_repeat_search_is_served_from_cache(self):
        photon, session = client(
            json_response(RECORDED)
        )  # one response: a second request would fail

        first = photon.search("paris")
        second = photon.search("paris")

        assert first == second
        assert len(session.requests) == 1

    def test_case_and_spacing_do_not_matter_to_the_cache(self):
        photon, session = client(json_response(RECORDED))

        photon.search("Paris")
        photon.search("  PARIS ")

        assert len(session.requests) == 1

    def test_no_match_is_cached_too(self):
        photon, session = client(json_response({"features": []}))

        assert photon.search("zzqqxxyy") == []
        assert photon.search("zzqqxxyy") == []
        assert len(session.requests) == 1

    def test_failures_are_not_cached(self):
        photon, _ = client(json_response({"message": "busy"}, status=503), json_response(RECORDED))

        with pytest.raises(UpstreamError):
            photon.search("paris")

        assert len(photon.search("paris")) == RESULT_LIMIT

    def test_long_queries_with_spaces_are_valid_cache_keys(self):
        photon, session = client(json_response({"features": []}))
        query = "paris texas " * 40  # Django warns about keys with spaces or over 250 characters

        with warnings.catch_warnings():
            warnings.simplefilter("error")
            photon.search(query)
            photon.search(query)

        assert len(session.requests) == 1
