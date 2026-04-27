import pytest
from coord_converter import process_coordinates

# fmt: off
# ┌──────────────────────────────────────────────────────────────────┬──────────────────┬────────────┬────────────┐
# │ input                                                            │ system           │ lat        │ lon        │
# ├──────────────────────────────────────────────────────────────────┼──────────────────┼────────────┼────────────┤
TEST_CASES = [
  { "input": "31.7767, 35.2345",                                      "system": "GEO",  "lat":  31.776700,  "lon":  35.234500 },  # baseline
  { "input": "31.7767, 35.2345abc",                                   "system": "GEO",  "lat":  31.776700,  "lon":  35.234500 },  # trailing alpha noise
  { "input": "  31.7767  ,  35.2345  ",                               "system": "GEO",  "lat":  31.776700,  "lon":  35.234500 },  # excess internal whitespace
  { "input": "31°46'36\" N, 35°13'25\" E",                            "system": "GEO",  "lat":  31.776667,  "lon":  35.223611 },  # DMS full with comma
  { "input": "-33.8688, 151.2093",                                    "system": "GEO",  "lat": -33.868800,  "lon": 151.209300 },  # negative lat (Sydney)
  { "input": "90.0, 180.0",                                           "system": "GEO",  "lat":  90.000000,  "lon": 180.000000 },  # boundary extremes
  { "input": "31.7767/35.2345",                                       "system": "GEO",  "lat":  31.776700,  "lon":  35.234500 },  # slash as separator
  { "input": "LAT 48.8566, LON 2.3522",                               "system": "GEO",  "lat":  48.856600,  "lon":   2.352200 },  # labeled Paris coords
  { "input": "31°46' N 35°13' E",                                     "system": "GEO",  "lat":  31.766667,  "lon":  35.216667 },  # DMS without seconds
  { "input": "31.776700000001, 35.234500000001",                      "system": "GEO",  "lat":  31.776700,  "lon":  35.234500 },  # beyond-6-decimal precision
]
# └──────────────────────────────────────────────────────────────────┴──────────────────┴────────────┴────────────┘
# fmt: on


@pytest.mark.parametrize("tc", TEST_CASES, ids=[tc["input"][:40] for tc in TEST_CASES])
def test_process_coordinates(tc):
    results = process_coordinates([tc["input"]])

    assert len(results) == 1
    r = results[0]

    assert r["system"] == tc["system"], (
        f"system mismatch — got {r['system']!r}, expected {tc['system']!r}"
    )

    if tc["lat"] is None:
        assert r["lat"] is None
    else:
        assert r["lat"] == pytest.approx(tc["lat"], abs=1e-4), (
            f"lat mismatch — got {r['lat']}, expected {tc['lat']}"
        )

    if tc["lon"] is None:
        assert r["lon"] is None
    else:
        assert r["lon"] == pytest.approx(tc["lon"], abs=1e-4), (
            f"lon mismatch — got {r['lon']}, expected {tc['lon']}"
        )
