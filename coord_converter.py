import re
from pyproj import Transformer, CRS

try:
    from shapely.geometry import Point as _ShapelyPoint
    _HAS_SHAPELY = True
except ImportError:
    _HAS_SHAPELY = False

CRS_GEO  = "WGS84_GEO"
CRS_UTM  = "WGS84_UTM"
CRS_ITM  = "ITM"
CRS_ICS  = "ICS"
CRS_MGRS = "MGRS"


def detect_coord_system(text):
    t = str(text).strip().upper()

    if any(kw in t for kw in ['GEO', 'LON', 'LAT', 'WGS']):
        return 'GEO'

    if re.search(r'\d+°\s*\d+\'(?:\s*\d+(?:\.\d+)?")?\s*[NSEW]?', t):
        return 'GEO'
 
    if (utm_match := re.search(r'(?:UTM\s*)?(\d{1,2}[A-Z])', t)):
        return f"UTM{utm_match.group(1)}"

    if re.match(r'^\d{1,2}[A-Z]{3}\d+$', t.replace(" ", "")):
        return 'MGRS'

    if re.match(r'^\d{6}(?:\.\d+)?[,\s]+\d{7}(?:\.\d+)?$', t):
        return 'ITM'

    if re.match(r'^\d{6}(?:\.\d+)?[,\s]+\d{6}(?:\.\d+)?$', t):
        return 'ICS'

    
    coords = [float(x) for x in re.findall(r'-?\d+(?:\.\d+)?', text)]

    if len(coords) == 2:
        if -180 <= coords[0] <= 180 and -90 <= coords[1] <= 90:
            return 'GEO'
        if 100000 <= coords[0] <= 999999 and 0 <= coords[1] <= 10000000:
            return 'UTM_GENERAL'

    return 'OTHER'


def parse_dms(text):
    """Parse degrees-minutes-seconds string to decimal degrees."""
    pattern = r'(\d+)°\s*(\d+(?:\.\d+)?)\'(?:\s*(\d+(?:\.\d+)?)")?\s*([NSEW])?'
    matches = re.findall(pattern, text.upper())
    values = []
    for m in matches:
        deg, mins, secs, direction = m
        dd = float(deg) + float(mins) / 60 + (float(secs) if secs else 0) / 3600
        if direction in ('S', 'W'):
            dd = -dd
        values.append(dd)
    return values


def parse_geo(text):
    """Return (lat, lon) from a GEO string."""
    if re.search(r'\d+°', text):
        vals = parse_dms(text)
        if len(vals) >= 2:
            return vals[0], vals[1]
    nums = [float(x) for x in re.findall(r'-?\d+(?:\.\d+)?', text)]
    if len(nums) >= 2:
        # assume lat, lon order
        return nums[0], nums[1]
    return None


def utm_to_wgs84(easting, northing, zone_number, zone_letter):
    northern = zone_letter >= 'N'
    crs_utm = CRS.from_dict({
        'proj': 'utm',
        'zone': zone_number,
        'north': northern,
        'ellps': 'WGS84',
    })
    transformer = Transformer.from_crs(crs_utm, CRS.from_epsg(4326), always_xy=True)
    lon, lat = transformer.transform(easting, northing)
    return lat, lon


def itm_to_wgs84(x, y):
    transformer = Transformer.from_crs(CRS.from_epsg(2039), CRS.from_epsg(4326), always_xy=True)
    lon, lat = transformer.transform(x, y)
    return lat, lon


def ics_to_wgs84(x, y):
    # Israel Cassini-Soldner (old grid) EPSG:28191
    transformer = Transformer.from_crs(CRS.from_epsg(28191), CRS.from_epsg(4326), always_xy=True)
    lon, lat = transformer.transform(x, y)
    return lat, lon


def mgrs_to_wgs84(mgrs_str):
    try:
        import mgrs as mgrs_lib
        m = mgrs_lib.MGRS()
        lat, lon = m.toLatLon(mgrs_str.replace(' ', ''))
        return lat, lon
    except ImportError:
        raise RuntimeError("Install 'mgrs' package: pip install mgrs")


def convert_to_wgs84(coord_text, system):
    nums = [float(x) for x in re.findall(r'-?\d+(?:\.\d+)?', coord_text)]

    if system == 'GEO':
        result = parse_geo(coord_text)
        return result

    if system == 'ITM':
        if len(nums) >= 2:
            return itm_to_wgs84(nums[0], nums[1])

    if system == 'ICS':
        if len(nums) >= 2:
            return ics_to_wgs84(nums[0], nums[1])

    if system == 'MGRS':
        return mgrs_to_wgs84(coord_text.strip())

    if system == 'UTM_GENERAL':
        # assume zone 36N (Israel area) if no zone info
        if len(nums) >= 2:
            return utm_to_wgs84(nums[0], nums[1], 36, 'N')

    # UTM with zone e.g. "UTM36N"
    utm_zone_match = re.match(r'UTM(\d{1,2})([A-Z])', system)
    if utm_zone_match:
        zone_num = int(utm_zone_match.group(1))
        zone_letter = utm_zone_match.group(2)
        # extract easting/northing from text
        coord_nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', coord_text)]
        # skip the zone number if it appears in the numbers
        coord_nums = [n for n in coord_nums if n != zone_num]
        if len(coord_nums) >= 2:
            return utm_to_wgs84(coord_nums[0], coord_nums[1], zone_num, zone_letter)

    return None


def process_coordinates(lines):
    """
    Main entry point. Receives a list of strings, each representing a single coordinate,
    detects the system for each, converts to WGS84, and returns
    a list of dicts: {input, system, lat, lon}.
    """
    lines = [l.strip() for l in lines if l.strip()]
    results = []

    for line in lines:
        system = detect_coord_system(line)
        try:
            latlon = convert_to_wgs84(line, system)
        except Exception as e:
            latlon = None

        entry = {
            'input': line,
            'system': system,
            'lat': round(latlon[0], 6) if latlon else None,
            'lon': round(latlon[1], 6) if latlon else None,
        }
        results.append(entry)

    return results


# ── smart_parse helpers ───────────────────────────────────────────────────────

def _suspect_crs(text: str) -> list:
    t = text.upper()
    suspects = set()

    if re.search(r'\b(GEO|WGS84?|LATITUDE|LONGITUDE)\b', t):
        suspects.add(CRS_GEO)
    if re.search(r'\bUTM\b', t):
        suspects.add(CRS_UTM)
    if re.search(r'\bITM\b', t):
        suspects.add(CRS_ITM)
    if re.search(r'\bICS\b', t):
        suspects.add(CRS_ICS)
    if re.search(r'\bMGRS\b', t):
        suspects.add(CRS_MGRS)

    if re.search(r'\d+°', t):
        suspects.add(CRS_GEO)
    if re.search(r'\b[NS]\b|\b[EW]\b', t):
        suspects.add(CRS_GEO)
    if re.search(r'\b(LAT|LON|NORTH|SOUTH|EAST|WEST)\b', t):
        suspects.add(CRS_GEO)

    # MGRS structural pattern: 1-2 zone digits + band letter + 2 square letters + even coord digits
    if re.search(r'\d{1,2}[A-Z]{3}\d{2,10}', t.replace(' ', '')):
        suspects.add(CRS_MGRS)

    # UTM zone designator: digits + valid latitude band letter
    if re.search(r'\b\d{1,2}[C-HJ-NP-X]\b', t):
        suspects.add(CRS_UTM)

    nums = re.findall(r'-?\d+(?:\.\d+)?', text)
    if len(nums) >= 2:
        a, b = float(nums[0]), float(nums[1])

        # ITM (EPSG:2039) Israel: easting 100k-300k, northing 350k-900k
        if 100000 <= a <= 299999 and 350000 <= b <= 900000:
            suspects.add(CRS_ITM)
        if 350000 <= a <= 900000 and 100000 <= b <= 299999:
            suspects.add(CRS_ITM)

        # ICS (EPSG:28191) Israel: easting 50k-300k, northing 0-350k
        if 50000 <= a <= 299999 and 0 <= b <= 349999:
            suspects.add(CRS_ICS)
        if 50000 <= b <= 299999 and 0 <= a <= 349999:
            suspects.add(CRS_ICS)

        # UTM: broad range — only via keyword/zone letter above
        if 100000 <= a <= 999999 and 0 <= b <= 10000000:
            suspects.add(CRS_UTM)

        # GEO decimal degrees
        if -180 <= a <= 180 and -90 <= b <= 90:
            suspects.add(CRS_GEO)
        if -90 <= a <= 90 and -180 <= b <= 180:
            suspects.add(CRS_GEO)

    if not suspects:
        suspects = set([CRS_GEO, CRS_UTM, CRS_ITM, CRS_ICS, CRS_MGRS])

    return list(suspects)


def _normalize_geo(text: str):
    """
    Default order: lon, lat — unless explicit label or DMS direction says otherwise.
    Returns "GEO lon=<f> lat=<f>" or None.
    """
    t = text.upper()

    dms_matches = re.findall(r'(\d+)°\s*(\d+(?:\.\d+)?)\'?\s*(?:(\d+(?:\.\d+)?)["″]?)?\s*([NSEW])?', t)
    if dms_matches and dms_matches[0][0]:
        parsed = []
        for deg, mins, secs, direction in dms_matches:
            if not deg:
                continue
            dd = float(deg) + float(mins or 0) / 60 + float(secs or 0) / 3600
            if direction in ('S', 'W'):
                dd = -dd
            parsed.append((dd, direction))

        if len(parsed) >= 2:
            lat = lon = None
            for val, dir_ in parsed:
                if dir_ in ('N', 'S'):
                    lat = val
                elif dir_ in ('E', 'W'):
                    lon = val
            if lat is None or lon is None:
                lat, lon = parsed[0][0], parsed[1][0]
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return f"GEO lon={lon:.6f} lat={lat:.6f}"
        return None

    nums = [float(x) for x in re.findall(r'-?\d+(?:\.\d+)?', text)]
    if len(nums) < 2:
        return None
    a, b = nums[0], nums[1]

    lat_pos = min((t.find(kw) for kw in ['LAT', 'LATITUDE', 'NORTH'] if kw in t), default=None)
    lon_pos = min((t.find(kw) for kw in ['LON', 'LONGITUDE', 'EAST'] if kw in t), default=None)

    if lat_pos is not None and (lon_pos is None or lat_pos < lon_pos):
        lat, lon = a, b
    else:
        lon, lat = a, b  # default: lon first

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None

    return f"GEO lon={lon:.6f} lat={lat:.6f}"


def _normalize_utm(text: str):
    """Returns "UTM zone=<num><letter> E=<easting> N=<northing>" or None."""
    t = text.upper()
    zone_match = re.search(r'\b(\d{1,2})([C-HJ-NP-X])\b', t)
    nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', text)]

    if zone_match:
        zone_num = int(zone_match.group(1))
        zone_letter = zone_match.group(2)
        coord_nums = [n for n in nums if n != float(zone_num) and n >= 1000]
    elif re.search(r'\bUTM\b', t) and len(nums) >= 2:
        zone_num, zone_letter = 36, 'N'
        coord_nums = [n for n in nums if n >= 1000]
    else:
        return None

    if len(coord_nums) < 2:
        return None
    easting, northing = coord_nums[0], coord_nums[1]

    if not (1 <= zone_num <= 60 and 100000 <= easting <= 999999 and 0 <= northing <= 10000000):
        return None

    return f"UTM zone={zone_num}{zone_letter} E={easting:.1f} N={northing:.1f}"


def _normalize_itm(text: str):
    """Returns "ITM E=<easting> N=<northing>" or None."""
    nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', text)]
    if len(nums) < 2:
        return None
    a, b = nums[0], nums[1]

    if 100000 <= a <= 299999 and 350000 <= b <= 900000:
        easting, northing = a, b
    elif 350000 <= a <= 900000 and 100000 <= b <= 299999:
        easting, northing = b, a
    else:
        return None

    return f"ITM E={easting:.1f} N={northing:.1f}"


def _normalize_ics(text: str):
    """Returns "ICS E=<easting> N=<northing>" or None."""
    nums = [float(x) for x in re.findall(r'\d+(?:\.\d+)?', text)]
    if len(nums) < 2:
        return None
    a, b = nums[0], nums[1]

    if 50000 <= a <= 299999 and 0 <= b <= 349999:
        easting, northing = a, b
    elif 50000 <= b <= 299999 and 0 <= a <= 349999:
        easting, northing = b, a
    else:
        return None

    return f"ICS E={easting:.1f} N={northing:.1f}"


def _normalize_mgrs(text: str):
    """Returns "MGRS <normalized>" or None."""
    try:
        import mgrs as mgrs_lib
    except ImportError:
        return None

    clean = re.sub(r'[^A-Z0-9]', '', text.upper())
    if not re.match(r'^\d{1,2}[A-Z]{3}\d{2,10}$', clean):
        return None
    coord_digits = re.sub(r'^\d{1,2}[A-Z]{3}', '', clean)
    if len(coord_digits) % 2 != 0:
        return None

    try:
        lat, lon = mgrs_lib.MGRS().toLatLon(clean)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        return f"MGRS {clean}"
    except Exception:
        return None


_NORMALIZERS = {
    CRS_GEO:  _normalize_geo,
    CRS_UTM:  _normalize_utm,
    CRS_ITM:  _normalize_itm,
    CRS_ICS:  _normalize_ics,
    CRS_MGRS: _normalize_mgrs,
}


def _normalized_to_point(normalized: str, crs: str):
    """Convert a normalized coordinate string to a Shapely Point (WGS84, lon/lat order)."""
    if not _HAS_SHAPELY:
        raise RuntimeError("Install shapely: pip install shapely")

    if crs == CRS_GEO:
        m = re.search(r'lon=(-?\d+(?:\.\d+)?)\s+lat=(-?\d+(?:\.\d+)?)', normalized)
        return _ShapelyPoint(float(m.group(1)), float(m.group(2)))

    if crs == CRS_UTM:
        m = re.search(r'zone=(\d{1,2})([A-Z])\s+E=(\d+(?:\.\d+)?)\s+N=(\d+(?:\.\d+)?)', normalized)
        zone_num, zone_letter = int(m.group(1)), m.group(2)
        easting, northing = float(m.group(3)), float(m.group(4))
        northern = zone_letter >= 'N'
        src = CRS.from_dict({'proj': 'utm', 'zone': zone_num, 'north': northern, 'ellps': 'WGS84'})
        lon, lat = Transformer.from_crs(src, CRS.from_epsg(4326), always_xy=True).transform(easting, northing)
        return _ShapelyPoint(lon, lat)

    if crs == CRS_ITM:
        m = re.search(r'E=(\d+(?:\.\d+)?)\s+N=(\d+(?:\.\d+)?)', normalized)
        easting, northing = float(m.group(1)), float(m.group(2))
        lon, lat = Transformer.from_crs(CRS.from_epsg(2039), CRS.from_epsg(4326), always_xy=True).transform(easting, northing)
        return _ShapelyPoint(lon, lat)

    if crs == CRS_ICS:
        m = re.search(r'E=(\d+(?:\.\d+)?)\s+N=(\d+(?:\.\d+)?)', normalized)
        easting, northing = float(m.group(1)), float(m.group(2))
        lon, lat = Transformer.from_crs(CRS.from_epsg(28191), CRS.from_epsg(4326), always_xy=True).transform(easting, northing)
        return _ShapelyPoint(lon, lat)

    if crs == CRS_MGRS:
        import mgrs as mgrs_lib
        lat, lon = mgrs_lib.MGRS().toLatLon(normalized.replace('MGRS ', ''))
        return _ShapelyPoint(lon, lat)

    return None


def smart_parse(text: str, text_id=None) -> dict:
    """
    Parse a coordinate string of unknown CRS into a WGS84 Shapely Point.

    Steps:
      1. Detect which CRS could plausibly match.
      2. Try normalizing under each candidate; keep non-None results.
      3. If exactly one succeeds, set crs + seems; if 0 or >1, record in notes.
      4. Convert the single match to a Shapely Point (WGS84, lon/lat).
    """
    result = {
        'text':    text,
        'text_id': text_id,
        'point':   None,
        'notes':   None,
        'error':   None,
        'crs':     None,
        'seems':   None,
    }

    try:
        suspects = _suspect_crs(text)

        successes = {}
        for crs in suspects:
            normalized = _NORMALIZERS[crs](text)
            if normalized is not None:
                successes[crs] = normalized

        if len(successes) == 0:
            result['notes'] = 'no CRS matched'
            return result

        if len(successes) > 1:
            result['notes'] = f"ambiguous — matched: {', '.join(successes.keys())}"
            return result

        crs, normalized = next(iter(successes.items()))
        result['crs']   = crs
        result['seems'] = normalized
        result['point'] = _normalized_to_point(normalized, crs)

    except Exception as exc:
        result['error'] = str(exc)

    return result


if __name__ == '__main__':
    samples = [
        ("31.7767, 35.2345",            "geo_decimal"),
        ("178000, 665000",              "itm_example"),
        ("36N 687000 3510000",          "utm_example"),
        ("31°46'36\" N 35°13'25\" E",   "dms_example"),
        ("1GEU87236471",                "mgrs_example"),
        ("LAT 32.0853, LON 34.7818",    "labeled_geo"),
        ("ICS 130000 162000",           "ics_example"),
    ]
    for text, tid in samples:
        r = smart_parse(text, tid)
        print(f"{tid}: crs={r['crs']} seems={r['seems']} point={r['point']} notes={r['notes']} error={r['error']}")
