from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

import requests
from requests.adapters import HTTPAdapter

log = logging.getLogger(__name__)

DEFAULT_MAX_DAYS = 25
MAX_DAYS = DEFAULT_MAX_DAYS

_TV2_DETAIL_CACHE = {}
_TV2_DETAIL_CACHE_MAX = 60000
_TV2_CACHE_LOCK = threading.Lock()

_ALLENTE_DAY_CACHE = {}
_ALLENTE_CACHE_TTL_SEC = 1800
_ALLENTE_CACHE_LOCK = threading.Lock()
_ALLENTE_DATE_LOCKS = {}

# =====================================================================
# GRUPPE 1: 3-7 DAGE (opdateres 4x om ugen -> 7.gz)
# =====================================================================
CHANNELS_6_7D = [
    {'type': 'allente', 'name': 'Viasat Golf', 'xmltv_id': 'ViasatGolf.dk', 'allente_id': '50077', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/165.png'},
    {'type': 'allente', 'name': 'SkyShowtime 1', 'xmltv_id': 'SkyShowtime1.dk', 'allente_id': '50133', 'logo_url': 'https://allente-static-files.akamaized.net/channel_logos/prod/800/50133-1.png'},
    {'type': 'allente', 'name': 'SkyShowtime 2', 'xmltv_id': 'SkyShowtime2.dk', 'allente_id': '50132', 'logo_url': 'https://allente-static-files.akamaized.net/channel_logos/prod/800/50132-1.png'},
    {'type': 'allente', 'name': 'V crime', 'xmltv_id': 'ViasatCrime.dk', 'allente_id': '50057', 'logo_url': 'https://allente-static-files.akamaized.net/channel_logos/prod/800/50057-2.png'},
    {'type': 'allente', 'name': 'V classics', 'xmltv_id': 'ViasatClassics.dk', 'allente_id': '50052', 'logo_url': 'https://allente-static-files.akamaized.net/channel_logos/prod/800/50052-1.png'},
    {'type': 'allente', 'name': 'HISTORY 2', 'xmltv_id': 'History2.dk', 'allente_id': '50008', 'logo_url': 'https://allente-static-files.akamaized.net/channel_logos/prod/800/50008-3.png'},
    {'type': 'allente', 'name': 'Love Nature', 'xmltv_id': 'LoveNature.dk', 'allente_id': '50142', 'logo_url': 'https://allente-static-files.akamaized.net/channel_logos/prod/800/50142-1.png'},
    {'type': 'allente', 'name': 'Nicktoons', 'xmltv_id': 'Nicktoons.dk', 'allente_id': '50085', 'logo_url': 'https://allente-static-files.akamaized.net/channel_logos/prod/800/50085-2.png'},
    {'type': 'tv2', 'name': 'BBC Earth', 'xmltv_id': 'BBCEarth.dk', 'api_id': '10061', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10061.png'},
    {'type': 'tv2', 'name': 'Folketinget', 'xmltv_id': 'Folketinget.dk', 'api_id': '10341', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10341.png'},
]

# =====================================================================
# GRUPPE 2: 12-29 DAGE (opdateres 2x om ugen -> 14.gz)
# =====================================================================
CHANNELS_14_29D = [
    # -- DR & DANSKE HOVEDKANALER --
    {'type': 'dr', 'name': 'DR1', 'xmltv_id': 'DR1.dk', 'dr_channel_id': '4b2f55f1-0a85-469a-b751-81617f455938', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/1.png'},
    {'type': 'dr', 'name': 'DR2', 'xmltv_id': 'DR2.dk', 'dr_channel_id': '1d3b66b5-c688-4127-99d7-ab648bff6c85', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/2.png'},
    {'type': 'dr', 'name': 'DR Ramasjang', 'xmltv_id': 'DRRamasjang.dk', 'dr_channel_id': '6bb0aa9b-4063-4bfd-88e8-643d3eba3617', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10153.png'},
    {
        'type': 'dr',
        'name': 'DR TVA Live',
        'xmltv_id': 'TVA.dr.dk',
        'dr_channel_id': 'ca6083dc-5c28-442a-b539-f5c0b3564a98',
        'logo_url': (
            "https://shain-api.drtv-platform.dr.dk/v1/dataservice/ResizeImage/$value"
            "?ResizeAction=%27fill%27&HorizontalAlignment=%27center%27&VerticalAlignment=%27top%27"
            "&Source=0&ImageId=%2701M0XGMAVT04R1KEYD87YRPQ1H%27"
            "&entityId=%27ca6083dc-5c28-442a-b539-f5c0b3564a98%27&entityType=%27Item%27"
            "&Width=512&Height=512"
        ),
    },
    {'type': 'tv2', 'name': 'TV 2 Danmark', 'xmltv_id': 'TV2.dk', 'api_id': '3', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/3.png'},
    {'type': 'tv2', 'name': 'TV 2 News', 'xmltv_id': 'TV2News.dk', 'api_id': '133', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/133.png'},
    {'type': 'tv2', 'name': 'TV 2 Charlie', 'xmltv_id': 'TV2Charlie.dk', 'api_id': '31', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/31.png'},
    {'type': 'tv2', 'name': 'TV 2 Fri', 'xmltv_id': 'TV2Fri.dk', 'api_id': '12566', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/12566.png'},
    {'type': 'tv2', 'name': 'TV 2 Echo', 'xmltv_id': 'TV2Echo.dk', 'api_id': '4', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/4.png'},
    {'type': 'tv2', 'name': 'TV2 Play Guld', 'xmltv_id': 'TV2PlayGuld.dk', 'api_id': '2147483566', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/2147483566.png'},
    {'type': 'tv2', 'name': 'TV2 Oiii', 'xmltv_id': 'TV2Oiii.dk', 'api_id': '2147483568', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/2147483568.png'},
    {'type': 'tv2', 'name': 'TV2 Comedy', 'xmltv_id': 'TV2Comedy.dk', 'api_id': '2147483567', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/2147483567.png'},
    {'type': 'tv2', 'name': 'DK4', 'xmltv_id': 'DK4.dk', 'api_id': '15', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/15.png'},
    {'type': 'tv2', 'name': 'Kanal Hovedstaden', 'xmltv_id': 'KanalHovedstaden.dk', 'api_id': '661', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/661.png'},

    # -- TV 2 REGIONER --
    {'type': 'tv2', 'name': 'TV 2 Kosmopol', 'xmltv_id': 'TV2Kosmopol.dk', 'api_id': '11616', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11616.png'},
    {'type': 'tv2', 'name': 'Regional - TV/Midt-Vest', 'xmltv_id': 'TVMidtVest.dk', 'api_id': '11611', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11611.png'},
    {'type': 'tv2', 'name': 'Regional - TV 2/Fyn', 'xmltv_id': 'TV2Fyn.dk', 'api_id': '11615', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11615.png'},
    {'type': 'tv2', 'name': 'Regional - TV Syd', 'xmltv_id': 'TVSyd.dk', 'api_id': '11614', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11614.png'},
    {'type': 'tv2', 'name': 'Regional - TV2 Øst', 'xmltv_id': 'TV2Oest.dk', 'api_id': '11613', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11613.png'},
    {'type': 'tv2', 'name': 'Regional - TV 2 / Østjylland', 'xmltv_id': 'TV2Oestjylland.dk', 'api_id': '11612', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11612.png'},
    {'type': 'tv2', 'name': 'Regional - TV 2/Bornholm', 'xmltv_id': 'TV2Bornholm.dk', 'api_id': '11617', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11617.png'},
    {'type': 'tv2', 'name': 'Regional - TV2/Nord Salto', 'xmltv_id': 'TV2Nord.dk', 'api_id': '11610', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11610.png'},

    # -- TV3 / VIAPLAY & WARNER BROS. DISCOVERY UNDERHOLDNING --
    {'type': 'tv2', 'name': 'TV3', 'xmltv_id': 'TV3.dk', 'api_id': '5', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/5.png'},
    {'type': 'tv2', 'name': 'TV3+', 'xmltv_id': 'TV3Plus.dk', 'api_id': '6', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/6.png'},
    {'type': 'tv2', 'name': 'TV3 Puls', 'xmltv_id': 'TV3Puls.dk', 'api_id': '10093', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10093.png'},
    {'type': 'tv2', 'name': 'TV3 Max', 'xmltv_id': 'TV3Max.dk', 'api_id': '12948', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/12948.png'},
    {'type': 'tv2', 'name': 'See', 'xmltv_id': 'See.dk', 'api_id': '695', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/695.png'},
    {'type': 'tv2', 'name': 'Kanal 4', 'xmltv_id': 'Kanal4.dk', 'api_id': '8', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/8.png'},
    {'type': 'tv2', 'name': 'Kanal 5', 'xmltv_id': 'Kanal5.dk', 'api_id': '7', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/7.png'},
    {'type': 'tv2', 'name': "6'eren", 'xmltv_id': '6eren.dk', 'api_id': '10066', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10066.png'},
    {'type': 'tv2', 'name': 'Canal9', 'xmltv_id': 'Canal9.dk', 'api_id': '10111', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10111.png'},

    # -- SPORTSKANALER --
    {'type': 'tv2', 'name': 'TV 2 Sport', 'xmltv_id': 'TV2Sport.dk', 'api_id': '77', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/77.png'},
    {'type': 'tv2', 'name': 'TV 2 Sport X', 'xmltv_id': 'TV2SportX.dk', 'api_id': '2147483561', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/2147483561.png'},
    {'type': 'tv2', 'name': 'TV3 Sport', 'xmltv_id': 'TV3Sport.dk', 'api_id': '156', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/156.png'},
    {'type': 'dr', 'name': 'Viaplay Sport News', 'xmltv_id': 'ViaplaySportNews.dk', 'dr_channel_id': '37ddb00e-85e8-4b96-ab32-3c0432613898', 'logo_url': 'https://allente-static-files.akamaized.net/channel_logos/prod/800/30057.png'},
    {'type': 'tv2', 'name': 'Eurosport 1', 'xmltv_id': 'Eurosport1.dk', 'api_id': '174', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/174.png'},
    {'type': 'tv2', 'name': 'Eurosport 2', 'xmltv_id': 'Eurosport2.dk', 'api_id': '37', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/37.png'},
    {'type': 'tv2', 'name': 'Viasat Ultra', 'xmltv_id': 'ViasatUltra.dk', 'api_id': '689', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/689.png'},
    {'type': 'sportlive', 'name': 'SPORT LIVE', 'xmltv_id': 'SportLive.dk', 'logo_url': 'https://sportlivedk.github.io/programoversigt/logo.png'},

    # -- FILM, SERIER & MUSIK --
    {'type': 'tv2', 'name': 'Viasat Film Premiere', 'xmltv_id': 'ViasatFilmPremiere.dk', 'api_id': '9', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/9.png'},
    {'type': 'tv2', 'name': 'Viasat Film Action', 'xmltv_id': 'ViasatFilmAction.dk', 'api_id': '10', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10.png'},
    {'type': 'tv2', 'name': 'Viasat Film Hits', 'xmltv_id': 'ViasatFilmHits.dk', 'api_id': '11', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11.png'},
    {'type': 'tv2', 'name': 'Viasat Film Family', 'xmltv_id': 'ViasatFilmFamily.dk', 'api_id': '12', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/12.png'},
    {'type': 'tv2', 'name': 'Viasat Series', 'xmltv_id': 'ViasatSeries.dk', 'api_id': '10070', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10070.png'},
    {'type': 'tv2', 'name': 'MTV', 'xmltv_id': 'MTV.dk', 'api_id': '71', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/71.png'},

    # -- DOKUMENTAR, NATUR & LIVSSTIL --
    {'type': 'tv2', 'name': 'Discovery Channel', 'xmltv_id': 'DiscoveryChannel.dk', 'api_id': '70', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/70.png'},
    {'type': 'tv2', 'name': 'Investigation Discovery', 'xmltv_id': 'InvestigationDiscovery.dk', 'api_id': '15049', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/15049.png'},
    {'type': 'tv2', 'name': 'Discovery Science', 'xmltv_id': 'DiscoveryScience.dk', 'api_id': '117', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/117.png'},
    {'type': 'tv2', 'name': 'TLC', 'xmltv_id': 'TLC.dk', 'api_id': '118', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/118.png'},
    {'type': 'tv2', 'name': 'Animal Planet', 'xmltv_id': 'AnimalPlanet.dk', 'api_id': '93', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/93.png'},
    {'type': 'tv2', 'name': 'National Geographic Channel', 'xmltv_id': 'NationalGeographic.dk', 'api_id': '94', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/94.png'},
    {'type': 'tv2', 'name': 'National Geographic Wild', 'xmltv_id': 'NatGeoWild.dk', 'api_id': '11572', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/11572.png'},
    {'type': 'tv2', 'name': 'BBC NORDIC', 'xmltv_id': 'BBCNordic.dk', 'api_id': '12396', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/12396.png'},
    {'type': 'tv2', 'name': 'History', 'xmltv_id': 'History.dk', 'api_id': '10159', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10159.png'},
    {'type': 'tv2', 'name': 'Travel Channel', 'xmltv_id': 'TravelChannel.dk', 'api_id': '215', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/215.png'},
    {'type': 'tv2', 'name': 'Viasat History', 'xmltv_id': 'ViasatHistory.dk', 'api_id': '39', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/39.png'},
    {'type': 'tv2', 'name': 'Viasat Nature', 'xmltv_id': 'ViasatNature.dk', 'api_id': '20', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/20.png'},
    {'type': 'tv2', 'name': 'Viasat Explorer', 'xmltv_id': 'ViasatExplore.dk', 'api_id': '19', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/19.png'},

    # -- BØRNEKANALER --
    {'type': 'tv2', 'name': 'Nickelodeon', 'xmltv_id': 'Nickelodeon.dk', 'api_id': '153', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/153.png'},
    {'type': 'tv2', 'name': 'Nickelodeon Junior', 'xmltv_id': 'NickelodeonJunior.dk', 'api_id': '10455', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10455.png'},
    {'type': 'tv2', 'name': 'Disney Channel Sca.', 'xmltv_id': 'DisneyChannel.dk', 'api_id': '14', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/14.png'},
    {'type': 'tv2', 'name': 'Cartoon Network', 'xmltv_id': 'CartoonNetwork.dk', 'api_id': '185', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/185.png'},
    {'type': 'tv2', 'name': 'Cartoonito', 'xmltv_id': 'Cartoonito.dk', 'api_id': '248', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/248.png'},

    # -- NABOLANDSKANALER I DK MED DANSK PROGRAMTEKST & BESKRIVELSE --
    {'type': 'tv2', 'name': 'NRK1', 'xmltv_id': 'NRK1.no', 'api_id': '130', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/130.png'},
    {'type': 'tv2', 'name': 'NRK2', 'xmltv_id': 'NRK2.no', 'api_id': '129', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/129.png'},
    {'type': 'dr', 'name': 'TV 2 Norge', 'xmltv_id': 'TV2Norge.no', 'dr_channel_id': '4e7465a3-f392-4271-9d42-14df587e0291', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/70.png'},
    {'type': 'tv2', 'name': 'TV 2 Zebra Norge', 'xmltv_id': 'TV2Zebra.no', 'api_id': '143', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/143.png'},
    {'type': 'tv2', 'name': 'TV3 Norge', 'xmltv_id': 'TV3.no', 'api_id': '24', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/24.png'},
    {'type': 'tv2', 'name': 'SVT1', 'xmltv_id': 'SVT1.se', 'api_id': '135', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/135.png'},
    {'type': 'tv2', 'name': 'SVT2', 'xmltv_id': 'SVT2.se', 'api_id': '136', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/136.png'},
    {'type': 'tv2', 'name': 'TV3 Sverige', 'xmltv_id': 'TV3.se', 'api_id': '21', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/21.png'},
    {'type': 'tv2', 'name': 'TV4 Sverige', 'xmltv_id': 'TV4Sverige.se', 'api_id': '111', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/111.png'},
    {'type': 'tv2', 'name': 'SF-kanalen', 'xmltv_id': 'SFKanalen.se', 'api_id': '10145', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10145.png'},
    {'type': 'tv2', 'name': 'ARD', 'xmltv_id': 'ARD.de', 'api_id': '162', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/162.png'},
    {'type': 'tv2', 'name': 'ZDF', 'xmltv_id': 'ZDF.de', 'api_id': '163', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/163.png'},
    {'type': 'tv2', 'name': 'NDR', 'xmltv_id': 'NDR.de', 'api_id': '188', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/188.png'},
    {'type': 'tv2', 'name': 'RTL', 'xmltv_id': 'RTL.de', 'api_id': '161', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/161.png'},
    {'type': 'tv2', 'name': 'RTL II', 'xmltv_id': 'RTL2.de', 'api_id': '221', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/221.png'},
    {'type': 'tv2', 'name': 'Sat1', 'xmltv_id': 'Sat1.de', 'api_id': '10510', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10510.png'},
    {'type': 'tv2', 'name': 'ProSieben', 'xmltv_id': 'ProSieben.de', 'api_id': '10511', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/10511.png'},
    {'type': 'tv2', 'name': 'SUPERRTL', 'xmltv_id': 'SuperRTL.de', 'api_id': '240', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/240.png'},
    {'type': 'tv2', 'name': 'VOX', 'xmltv_id': 'VOX.de', 'api_id': '218', 'logo_url': 'https://epg-channel-logos.tv2a.dk/logo/218.png'},
]

CHANNEL_GROUPS = {
    '6_7d': CHANNELS_6_7D,
    '14_29d': CHANNELS_14_29D,
}

# Combined list for backward compatibility
CHANNELS = CHANNELS_6_7D + CHANNELS_14_29D


def _get_copenhagen_tz():
    if ZoneInfo:
        try:
            return ZoneInfo("Europe/Copenhagen")
        except Exception:
            pass
    now_utc = datetime.now(timezone.utc)
    is_summer = 3 <= now_utc.month <= 10
    return timezone(timedelta(hours=2 if is_summer else 1))


def _resolve_target_days(max_days, source_cap=DEFAULT_MAX_DAYS):
    """
    Always fetch the maximum available horizon for each source unless
    XMLTV_STRICT_MAX_DAYS=1 is explicitly set in the environment.
    """
    if max_days is None:
        return source_cap
    days = int(max_days)
    if os.environ.get("XMLTV_STRICT_MAX_DAYS") == "1":
        return max(1, days)
    return max(days, source_cap)


def format_time_for_xmltv(dt_obj):
    return dt_obj.strftime('%Y%m%d%H%M%S %z')


def parse_iso_datetime(dt_str):
    if dt_str.endswith('Z'):
        dt_str = dt_str[:-1] + '+00:00'
    return datetime.fromisoformat(dt_str)


def _dedupe_strings(values):
    seen = set()
    out = []
    for val in values or []:
        if not val or not isinstance(val, str):
            continue
        cleaned = val.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


def fetch_tv2_program_details(session, program_id, api_channel_id):
    cache_key = (str(api_channel_id), str(program_id))
    with _TV2_CACHE_LOCK:
        if cache_key in _TV2_DETAIL_CACHE:
            return _TV2_DETAIL_CACHE[cache_key]

    program_api_url = f"https://tvtid-api.api.tv2.dk/api/tvtid/v1/schedules/channels/{api_channel_id}/programs/{program_id}"
    try:
        response = session.get(program_api_url, timeout=8)
        response.raise_for_status()
        detail = response.json()
        if isinstance(detail, dict):
            with _TV2_CACHE_LOCK:
                if len(_TV2_DETAIL_CACHE) >= _TV2_DETAIL_CACHE_MAX:
                    _TV2_DETAIL_CACHE.clear()
                _TV2_DETAIL_CACHE[cache_key] = detail
        return detail
    except Exception:
        return None


def parse_and_fetch_tv2_programs(channel_config, max_days, session):
    """
    Fetches schedules directly via the TV2 dayviews JSON API (up to ~25 days ahead)
    and enriches programs concurrently with Danish descriptions and images.
    """
    program_elements = []
    cph_tz = _get_copenhagen_tz()
    base_date = datetime.now(cph_tz).date()
    seen_keys = set()
    api_id = channel_config['api_id']
    target_days = _resolve_target_days(max_days, source_cap=DEFAULT_MAX_DAYS)

    raw_entries = []
    consecutive_empty_days = 0

    for day_offset in range(target_days):
        target_date = base_date + timedelta(days=day_offset)
        date_str = target_date.strftime('%Y-%m-%d')
        api_url = f"https://tvtid-api.api.tv2.dk/api/tvtid/v1/epg/dayviews/{date_str}?ch={api_id}"

        response = session.get(api_url, timeout=12)
        if response.status_code in (400, 404) and day_offset > 0:
            break
        if response.status_code >= 500 and day_offset >= 2:
            log.warning(
                "TV2 API returned %d on %s (+%dd) for %s — skipping that date and keeping collected days",
                response.status_code, date_str, day_offset, channel_config['name'],
            )
            consecutive_empty_days += 1
            if consecutive_empty_days >= 3:
                break
            continue
        response.raise_for_status()
        data = response.json()

        programs = data[0].get('programs', []) if (data and isinstance(data, list)) else []
        if not programs:
            if day_offset >= 2:
                consecutive_empty_days += 1
                if consecutive_empty_days >= 5:
                    break
            continue

        consecutive_empty_days = 0
        for prog in programs:
            start_raw = prog.get('start')
            stop_raw = prog.get('stop')
            if start_raw is None or stop_raw is None:
                continue

            if isinstance(start_raw, (int, float)):
                start_dt = datetime.fromtimestamp(start_raw, tz=cph_tz)
            else:
                start_dt = parse_iso_datetime(str(start_raw)).astimezone(cph_tz)

            if isinstance(stop_raw, (int, float)):
                end_dt = datetime.fromtimestamp(stop_raw, tz=cph_tz)
            else:
                end_dt = parse_iso_datetime(str(stop_raw)).astimezone(cph_tz)

            start_xml = format_time_for_xmltv(start_dt)
            stop_xml = format_time_for_xmltv(end_dt)

            unique_key = f"{channel_config['xmltv_id']}_{start_xml}"
            if unique_key in seen_keys:
                continue
            seen_keys.add(unique_key)
            raw_entries.append((start_xml, stop_xml, prog))

    if not raw_entries:
        raise Exception(f"Found no programs via TV2 API for {channel_config['name']} ({api_id}).")

    prog_ids = list({str(p.get('id')) for _, _, p in raw_entries if p.get('id')})
    details_by_id = {}
    if prog_ids:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {pid: pool.submit(fetch_tv2_program_details, session, pid, api_id) for pid in prog_ids}
            for pid, fut in futures.items():
                res = fut.result()
                if isinstance(res, dict):
                    details_by_id[pid] = res.get('program', {}) or {}

    for start_xml, stop_xml, prog in raw_entries:
        program_id = str(prog.get('id')) if prog.get('id') else None
        prog_data = details_by_id.get(program_id, {}) if program_id else {}

        programme = ET.Element("programme", {
            "start": start_xml,
            "stop": stop_xml,
            "channel": channel_config['xmltv_id']
        })

        title = prog_data.get('title') or prog.get('title') or "Program"
        ET.SubElement(programme, "title", lang="da").text = title

        sub_title = prog_data.get('episodeTitle') or prog.get('episodeTitle')
        if sub_title and sub_title != title:
            ET.SubElement(programme, "sub-title", lang="da").text = sub_title

        desc = prog_data.get('desc') or prog_data.get('teaser')
        if desc:
            ET.SubElement(programme, "desc", lang="da").text = desc

        prod_year = prog_data.get('prodYear')
        if prod_year:
            ET.SubElement(programme, "date").text = str(prod_year)

        categories = _dedupe_strings(prog_data.get('categories') or prog.get('categories') or [])
        for cat in categories:
            ET.SubElement(programme, "category", lang="da").text = cat

        season_num = prog_data.get('season')
        episode_num = prog_data.get('episode')
        if isinstance(episode_num, int) and episode_num > 0:
            s_part = str(season_num - 1) if (isinstance(season_num, int) and season_num > 0) else ""
            ET.SubElement(programme, "episode-num", system="xmltv_ns").text = f"{s_part}.{episode_num - 1}."

        imgs = (prog_data.get('imgs') or {}).get('images') or []
        if imgs:
            landscapes = [img['url'] for img in imgs if img.get('url') and img.get('width', 0) > img.get('height', 0)]
            image_url = landscapes[0] if landscapes else imgs[0].get('url')
            if image_url:
                ET.SubElement(programme, "icon", src=image_url)

        if prog.get('live') or prog_data.get('live'):
            ET.SubElement(programme, "live")
        elif prog.get('premiere') or prog_data.get('premiere'):
            ET.SubElement(programme, "premiere")
        elif prog.get('rerun') or prog_data.get('rerun'):
            ET.SubElement(programme, "previously-shown")

        program_elements.append(programme)

    return program_elements


def _get_allente_day_channels(session, date_str):
    """
    Fetches and caches one day of Allente DK EPG data across all Allente channels
    so fetching all 9 Allente channels only performs 1 HTTP request per date.
    """
    now_mono = time.monotonic()
    with _ALLENTE_CACHE_LOCK:
        cached = _ALLENTE_DAY_CACHE.get(date_str)
        if cached and (now_mono - cached[0]) < _ALLENTE_CACHE_TTL_SEC:
            return cached[1]
        date_lock = _ALLENTE_DATE_LOCKS.setdefault(date_str, threading.Lock())

    with date_lock:
        now_mono = time.monotonic()
        with _ALLENTE_CACHE_LOCK:
            cached = _ALLENTE_DAY_CACHE.get(date_str)
            if cached and (now_mono - cached[0]) < _ALLENTE_CACHE_TTL_SEC:
                return cached[1]

        api_url = f"https://www.allente.dk/api/epg/refetch-epg-data?Start={date_str}"
        response = session.get(api_url, headers={'Accept': 'application/json'}, timeout=20)
        response.raise_for_status()
        payload = response.json()
        channels_map = {}
        for ch in (payload.get('channels') or []):
            cid = str(ch.get('id', '')).strip()
            if cid:
                channels_map[cid] = ch.get('programs') or []

        with _ALLENTE_CACHE_LOCK:
            if len(_ALLENTE_DAY_CACHE) > 20:
                _ALLENTE_DAY_CACHE.clear()
            _ALLENTE_DAY_CACHE[date_str] = (time.monotonic(), channels_map)
        return channels_map


def parse_and_fetch_allente_programs(channel_config, max_days, session):
    """
    Fetches schedules via Allente Denmark's open JSON API (typically 6-7 days ahead)
    with full Danish titles, descriptions, categories, episode numbers, and images.
    """
    program_elements = []
    cph_tz = _get_copenhagen_tz()
    base_date = datetime.now(cph_tz).date()
    seen_keys = set()
    allente_id = str(channel_config['allente_id'])
    target_days = _resolve_target_days(max_days, source_cap=8)

    for day_offset in range(target_days):
        target_date = base_date + timedelta(days=day_offset)
        date_str = target_date.strftime('%Y-%m-%d')
        channels_map = _get_allente_day_channels(session, date_str)
        programs = channels_map.get(allente_id, [])

        if not programs and day_offset >= 1:
            break

        for prog in programs:
            title = (prog.get('title') or '').strip()
            if not title or title.lower() == 'airing break':
                continue

            start_raw = prog.get('eventStart')
            stop_raw = prog.get('eventEnd')
            if not start_raw or not stop_raw:
                continue

            start_dt = parse_iso_datetime(str(start_raw)).astimezone(cph_tz)
            end_dt = parse_iso_datetime(str(stop_raw)).astimezone(cph_tz)
            if end_dt <= start_dt:
                continue

            start_xml = format_time_for_xmltv(start_dt)
            stop_xml = format_time_for_xmltv(end_dt)

            unique_key = f"{channel_config['xmltv_id']}_{start_xml}"
            if unique_key in seen_keys:
                continue
            seen_keys.add(unique_key)

            programme = ET.Element("programme", {
                "start": start_xml,
                "stop": stop_xml,
                "channel": channel_config['xmltv_id']
            })

            ET.SubElement(programme, "title", lang="da").text = title

            desc = (prog.get('shortDescription') or prog.get('description') or '').strip()
            if desc:
                ET.SubElement(programme, "desc", lang="da").text = desc

            release_year = prog.get('releaseYear')
            if isinstance(release_year, int) and release_year > 1900:
                ET.SubElement(programme, "date").text = str(release_year)

            for cat in _dedupe_strings(prog.get('genres') or []):
                ET.SubElement(programme, "category", lang="da").text = cat

            season_num = prog.get('seasonNumber')
            episode_num = prog.get('episodeNumber')
            if isinstance(episode_num, int) and episode_num > 0:
                s_part = str(season_num - 1) if (isinstance(season_num, int) and 0 < season_num < 1900) else ""
                ET.SubElement(programme, "episode-num", system="xmltv_ns").text = f"{s_part}.{episode_num - 1}."

            splash_url = (prog.get('splashImageUri') or '').strip()
            if splash_url:
                ET.SubElement(programme, "icon", src=splash_url.replace(' ', '%20'))

            program_elements.append(programme)

    if not program_elements:
        raise Exception(f"Found no programs via Allente API for {channel_config['name']} ({allente_id}).")

    return program_elements


_DR_EXPIRY_SUFFIX_RE = re.compile(r"\s*Udløber:\s*\d{1,2}\.\s*\w+\.?\s*\d{4}\s*$", re.IGNORECASE)


def parse_and_fetch_dr_programs(channel_config, max_days, session):
    """
    Fetches schedules directly via DR's drtv-platform API (up to ~21 days ahead)
    for DR1, DR2, DR Ramasjang, and DR TVA Live.
    """
    program_elements = []
    cph_tz = _get_copenhagen_tz()
    base_date = datetime.now(cph_tz).date()
    seen_keys = set()
    channel_id = channel_config.get('dr_channel_id', 'ca6083dc-5c28-442a-b539-f5c0b3564a98')
    target_days = _resolve_target_days(max_days, source_cap=DEFAULT_MAX_DAYS)
    consecutive_empty_days = 0

    for day_offset in range(target_days):
        target_date = base_date + timedelta(days=day_offset)
        date_str = target_date.strftime('%Y-%m-%d')
        api_url = (
            f"https://api.drtv-platform.dr.dk/api/schedules"
            f"?channels={channel_id}&date={date_str}&hour=0&duration=24&lang=da"
        )

        headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json', 'Origin': 'https://www.dr.dk'}
        response = session.get(api_url, headers=headers, timeout=15)

        if response.status_code in (400, 404) and day_offset > 0:
            break
        if response.status_code != 200:
            raise Exception(f"DR API returned {response.status_code} for date {date_str}")

        data = response.json()
        schedules = data[0].get('schedules', []) if (data and isinstance(data, list)) else []
        if not schedules:
            if day_offset >= 1:
                consecutive_empty_days += 1
                if consecutive_empty_days >= 2:
                    break
            continue

        consecutive_empty_days = 0
        for item in schedules:
            item_info = item.get('item') or {}
            start_raw, end_raw = item.get('startDate'), item.get('endDate')
            if not start_raw or not end_raw:
                continue

            prog_start = parse_iso_datetime(start_raw).astimezone(cph_tz)
            prog_end = parse_iso_datetime(end_raw).astimezone(cph_tz)
            if prog_end <= prog_start:
                continue
            start_xml = format_time_for_xmltv(prog_start)
            stop_xml = format_time_for_xmltv(prog_end)

            unique_key = f"{channel_config['xmltv_id']}_{start_xml}"
            if unique_key in seen_keys:
                continue
            seen_keys.add(unique_key)

            programme = ET.Element("programme", {
                "start": start_xml,
                "stop": stop_xml,
                "channel": channel_config['xmltv_id']
            })

            title = (item_info.get('title') or item.get('title') or "Program").strip()
            ET.SubElement(programme, "title", lang="da").text = title

            sub_title = (
                item_info.get('contextualTitle')
                or item_info.get('episodeTitle')
                or item_info.get('subTitle')
                or ''
            ).strip()
            if sub_title and sub_title != title:
                ET.SubElement(programme, "sub-title", lang="da").text = sub_title

            raw_desc = (item_info.get('description') or item_info.get('shortDescription') or '').strip()
            desc = _DR_EXPIRY_SUFFIX_RE.sub("", raw_desc).strip()
            if desc:
                ET.SubElement(programme, "desc", lang="da").text = desc

            for cat in _dedupe_strings(item_info.get('genres') or item_info.get('categories') or []):
                ET.SubElement(programme, "category", lang="da").text = cat

            season_num = item_info.get('seasonNumber')
            episode_num = item_info.get('episodeNumber')
            if isinstance(episode_num, int) and episode_num > 0:
                s_part = str(season_num - 1) if (isinstance(season_num, int) and 0 < season_num < 1900) else ""
                ET.SubElement(programme, "episode-num", system="xmltv_ns").text = f"{s_part}.{episode_num - 1}."

            images = item_info.get('images') or {}
            img_url = images.get('wallpaper') or images.get('tile') or images.get('poster')
            if img_url:
                ET.SubElement(programme, "icon", src=img_url)

            if item.get('live'):
                ET.SubElement(programme, "live")
            elif item.get('repeat'):
                ET.SubElement(programme, "previously-shown")

            program_elements.append(programme)

    if not program_elements:
        raise Exception(f"Found no programs via DR API for {channel_config['name']}.")

    return program_elements


def parse_and_fetch_sportlive_programs(channel_config, max_days, session):
    """
    Fetches schedules directly from SPORT LIVE's public XML feed (up to ~29 days ahead).
    """
    program_elements = []
    xmltv_channel_id = channel_config['xmltv_id']
    urls = [
        "https://sportlivedk.github.io/programoversigt/sportlive_program.xml",
        "https://raw.githubusercontent.com/sportlivedk/programoversigt/main/sportlive_program.xml"
    ]
    response_content = None
    for url in urls:
        try:
            resp = session.get(url, timeout=12)
            if resp.status_code == 200 and resp.content.strip():
                response_content = resp.content
                break
        except Exception as e:
            log.warning("Failed fetching SPORT LIVE from %s: %s", url, e)

    if not response_content:
        raise Exception("Could not fetch SPORT LIVE XML feed from any URL.")

    root = ET.fromstring(response_content)
    events = root.findall('.//Event')
    cph_tz = _get_copenhagen_tz()
    now_local = datetime.now(cph_tz)
    target_days = _resolve_target_days(max_days, source_cap=30)
    cutoff_dt = now_local + timedelta(days=target_days + 1)

    parsed_entries = []
    for ev in events:
        raw_date = ev.findtext('Date', '').strip()
        raw_time = ev.findtext('StartTime', '').strip()
        title = ev.findtext('Title', '').strip()
        if not raw_date or not raw_time or not title:
            continue

        dt_local = None
        for date_fmt in ("%d/%m/%Y %H:%M", "%d/%m-%Y %H:%M"):
            try:
                dt_local = datetime.strptime(f"{raw_date} {raw_time}", date_fmt).replace(tzinfo=cph_tz)
                break
            except ValueError:
                continue

        if not dt_local:
            continue

        parsed_entries.append((dt_local, ev, title))

    parsed_entries.sort(key=lambda x: x[0])
    seen_keys = set()

    for idx, (dt_start, ev, title) in enumerate(parsed_entries):
        if dt_start > cutoff_dt:
            continue

        if idx + 1 < len(parsed_entries):
            dt_stop = parsed_entries[idx + 1][0]
            if dt_stop <= dt_start:
                dt_stop = dt_start + timedelta(hours=1)
        else:
            dt_stop = dt_start + timedelta(hours=1)

        start_xml = format_time_for_xmltv(dt_start)
        unique_key = f"{xmltv_channel_id}_{start_xml}"
        if unique_key in seen_keys:
            continue
        seen_keys.add(unique_key)

        programme = ET.Element("programme", {
            "start": start_xml,
            "stop": format_time_for_xmltv(dt_stop),
            "channel": xmltv_channel_id
        })

        ET.SubElement(programme, "title", lang="da").text = title

        subtitle = ev.findtext('EpisodeTitle', '').strip()
        if subtitle and subtitle != title:
            ET.SubElement(programme, "sub-title", lang="da").text = subtitle

        desc = ev.findtext('LongDescription', '').strip() or ev.findtext('ShortDescription', '').strip()
        if desc:
            ET.SubElement(programme, "desc", lang="da").text = desc

        ET.SubElement(programme, "category", lang="da").text = "Sport"
        genre = ev.findtext('PrimaryGenre', '').strip()
        if genre and genre.lower() != 'sport':
            ET.SubElement(programme, "category", lang="da").text = genre

        still_url = ev.findtext('StillSceneUrl', '').strip()
        if still_url:
            ET.SubElement(programme, "icon", src=still_url)

        status_val = ev.findtext('Status', '').strip().lower()
        if status_val == 'live':
            ET.SubElement(programme, 'live')
        elif status_val == 'premiere':
            ET.SubElement(programme, 'premiere')
        elif status_val in ['repeat', 'relive']:
            ET.SubElement(programme, 'previously-shown')

        program_elements.append(programme)

    if not program_elements:
        raise Exception("Found no programs in SPORT LIVE XML feed.")

    return program_elements


def fetch_channel(channel_config, max_days=DEFAULT_MAX_DAYS, retries=2):
    """
    Fetch ONE channel and return its <programme> elements serialised as strings.
    Routes by channel_config['type']: 'tv2', 'allente', 'sportlive', or 'dr'.
    """
    channel_type = channel_config.get('type')
    last_error = None
    for attempt in range(retries + 1):
        session = requests.Session()
        adapter = HTTPAdapter(pool_connections=16, pool_maxsize=16)
        session.mount('https://', adapter)
        session.mount('http://', adapter)
        session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept-Language': 'da-DK,da;q=0.9,en-US;q=0.8,en;q=0.7'
        })
        try:
            if channel_type == 'tv2':
                elements = parse_and_fetch_tv2_programs(channel_config, max_days, session)
            elif channel_type == 'allente':
                elements = parse_and_fetch_allente_programs(channel_config, max_days, session)
            elif channel_type == 'sportlive':
                elements = parse_and_fetch_sportlive_programs(channel_config, max_days, session)
            else:
                elements = parse_and_fetch_dr_programs(channel_config, max_days, session)
            return [ET.tostring(el, encoding='unicode') for el in elements]
        except Exception as e:
            last_error = e
            log.warning("%s attempt %d/%d failed: %s", channel_config['name'], attempt + 1, retries + 1, e)
            time.sleep(2 * (attempt + 1))
        finally:
            session.close()
    raise last_error


def build_xmltv(programmes_by_channel, channels=None, generator_name='XMLTV-Extractor-DK-v3.1'):
    """
    Build the complete XMLTV document (bytes) for the given channels list
    (defaults to all CHANNELS if omitted).
    """
    target_channels = CHANNELS if channels is None else channels
    tv_element = ET.Element('tv')
    tv_element.set('generator-info-name', generator_name)

    for channel_config in target_channels:
        channel_element = ET.SubElement(tv_element, 'channel')
        channel_element.set('id', channel_config['xmltv_id'])
        display_name_element = ET.SubElement(channel_element, 'display-name')
        display_name_element.text = channel_config['name']
        display_name_element.set('lang', 'da')
        ET.SubElement(channel_element, 'icon', src=channel_config['logo_url'])

    for channel_config in target_channels:
        for xml_str in programmes_by_channel.get(channel_config['xmltv_id'], []):
            tv_element.append(ET.fromstring(xml_str))

    ET.indent(tv_element, space="  ")
    return ET.tostring(tv_element, encoding='utf-8', xml_declaration=True)
