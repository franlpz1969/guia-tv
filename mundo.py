"""Canales de otros países que emiten en abierto -> mundo.json.

Parte de la lista pública de TDTChannels y deja solo los que responden ahora mismo
y se pueden reproducir dentro de una página."""
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SOURCE = "https://www.tdtchannels.com/lists/tv.json"
ORIGIN = "https://franlpz1969.github.io"
REGIONS = {"Int. Europa": "Europa", "Int. América": "América", "Int. Asia": "Asia", "Int. África": "África",
           "Int. Otros": "Temáticos", "Deportivos Int.": "Deportes", "Musicales": "Música"}
SKIP_FLAGS = {"GEO", "NONAV", "EVT", "UAG", "REF", "REFI1"}
SKIP_NAMES = re.compile(r"^(Miami TV|TVE Internacional|TV3 CAT|Star TVE)")
SECRET = re.compile(r"[?&](token|key|u|p|sig|hash)=|\[", re.I)


def get(url, limit=400_000):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140 Safari/537.36",
        "Origin": ORIGIN, "Referer": ORIGIN + "/", "Accept-Language": "es"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read(limit).decode("utf-8", "replace"), response.headers


def hls_ok(url):
    """La lista de reproducción responde y permite que la lea otra página."""
    try:
        text, headers = get(url)
    except Exception:
        return False
    return text.lstrip("\ufeff \n").startswith("#EXTM3U") and headers.get("Access-Control-Allow-Origin") in ("*", ORIGIN)


def youtube_live(url):
    """Identificador del vídeo en directo, '' si no emite, None si YouTube no deja comprobarlo."""
    try:
        text, _ = get(url, 3_000_000)
    except Exception:
        return None
    found = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', text)
    if not found:
        return "" if "channel/" in text and "consent.youtube" not in text else None
    live = '"isLiveNow":true' in text or '"isLive":true' in text
    return found.group(1) if live and '"playableInEmbed":true' in text else ""


def check(channel):
    streams, embed, unknown = [], "", False
    for option in channel.get("options", []):
        url = option["url"]
        if not url.startswith("https://") or SECRET.search(url):
            continue
        if option["format"] == "m3u8" and len(streams) < 2 and hls_ok(url):
            streams.append(url)
        elif option["format"] == "youtube" and not embed and not streams:
            video = youtube_live(url)
            if video:
                embed = "https://www.youtube-nocookie.com/embed/" + video
            elif video is None:
                unknown = True
        elif option["format"] == "stream" and url.startswith("https://geo.dailymotion.com/player/"):
            embed = embed or url
    if not streams and not embed:
        return "unknown" if unknown else None
    entry = {"name": channel["name"], "region": channel["region"], "u": streams[:2]}
    if embed and not streams:
        entry["e"] = embed
    if (channel.get("web") or "").startswith("https://"):
        entry["w"] = channel["web"]
    if (channel.get("logo") or "").startswith("https://"):
        entry["l"] = channel["logo"]
    return entry


def build():
    request = urllib.request.Request(SOURCE, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.load(response)
    channels = []
    for country in data["countries"]:
        for ambit in country["ambits"]:
            region = REGIONS.get(ambit["name"])
            for channel in ambit["channels"] if region else []:
                if not SKIP_FLAGS & set(channel.get("extra_info") or []) and not SKIP_NAMES.match(channel["name"]):
                    channels.append({**channel, "region": region})
    with ThreadPoolExecutor(12) as pool:
        results = list(pool.map(check, channels))
    print("candidatos", len(channels), "sin comprobar", results.count("unknown"))
    return [r for r in results if isinstance(r, dict)]


if __name__ == "__main__":
    world = build()
    if len(world) < 10:
        raise SystemExit("Muy pocos canales: algo ha fallado")
    with open("mundo.json", "w", encoding="utf-8") as f:
        json.dump(world, f, ensure_ascii=False, separators=(",", ":"))
    print(len(world), "canales en directo:", ", ".join(w["name"] + ("*" if "e" in w else "") for w in world))
