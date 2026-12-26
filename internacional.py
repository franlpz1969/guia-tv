"""Guías de otros países (XMLTV) -> guia-int.json. Si una fuente falla, se omite ese país."""
import datetime as dt
import gzip
import io
import json
import time
import urllib.request
import xml.etree.ElementTree as ET

from actualizar import clean, cover

RIVER = "https://raw.githubusercontent.com/riverpso/epg/main/"
PUBLISHED = "https://franlpz1969.github.io/guia-tv/guia-int.json"
DIARIA = "https://github.com/worldwide-tv-logos/epg/releases/download/{}/{}.xml.gz"

# país -> {identificador en la fuente: nombre visible}
SEMANALES = {
    "uk": ("epg.xml.gz", {
        "BBC.One.uk": "BBC One", "BBC.Two.uk": "BBC Two", "ITV1.uk": "ITV1", "Channel.4.uk": "Channel 4",
        "BBC.Four.uk": "BBC Four", "ITV2.uk": "ITV2", "ITV3.uk": "ITV3", "E4.uk": "E4", "Film4.uk": "Film4",
        "BBC.News.uk": "BBC News", "Sky.News.uk": "Sky News"}),
    "pt": ("epg.xml.gz", {
        "RTP1.nos.pt": "RTP1", "RTP2.nos.pt": "RTP2", "SIC.nos.pt": "SIC", "TVI.nos.pt": "TVI",
        "SIC.Notícias.nos.pt": "SIC Notícias", "RTP.Notícias.HD.nos.pt": "RTP Notícias",
        "CNN.Portugal.HD.nos.pt": "CNN Portugal"}),
}
# Francia e Italia: un fichero por día, se buscan los canales por nombre
DIARIAS = {
    "fr": ["TF1", "France 2", "France 3", "France 4", "France 5", "M6", "arte", "TMC", "W9", "BFM TV", "CNews"],
    "it": ["Rai 1", "Rai 2", "Rai 3", "Rete 4", "Canale 5", "Italia 1", "LA7", "TV8", "Nove", "Sky TG24"],
}


def download(url, tries=3):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except Exception as error:
            print("intento", attempt, "fallido:", url, error)
            if attempt == tries or getattr(error, "code", 0) == 404:
                raise
            time.sleep(15 * attempt)


def keep_previous(guide, now):
    """Si a un país o canal le faltan datos, conserva los de la última publicación."""
    try:
        previous = json.loads(download(PUBLISHED))
    except Exception:
        return guide
    fresh = {c["name"]: c for c in guide if any(e["hf"] > now for e in c["events"])}
    result = dict(fresh)
    for channel in previous:
        events = [e for e in channel["events"] if e["hf"] > now - 6 * 3600]
        if channel["name"] not in fresh and any(e["hf"] > now for e in events):
            result[channel["name"]] = {**channel, "events": events}
            print("se conserva lo anterior:", channel["country"], channel["name"])
    names = [n for _, c in SEMANALES.values() for n in c.values()] + [n for c in DIARIAS.values() for n in c]
    return sorted(result.values(), key=lambda c: names.index(c["name"]) if c["name"] in names else 999)


def stamp(value):
    return int(dt.datetime.strptime(value, "%Y%m%d%H%M%S %z").timestamp())


def read(data, wanted, events, now, by_name=False):
    """Añade a events[nombre] los programas de los canales pedidos."""
    ids = {} if by_name else dict(wanted)
    for _, node in ET.iterparse(gzip.GzipFile(fileobj=io.BytesIO(data))):
        if node.tag == "channel":
            name = node.findtext("display-name")
            if by_name and name in wanted:
                ids[node.get("id")] = name
            node.clear()
        elif node.tag == "programme":
            name = ids.get(node.get("channel"))
            if name and node.get("stop"):
                start, stop = stamp(node.get("start")), stamp(node.get("stop"))
                if stop > now - 6 * 3600 and stop > start:
                    desc = clean(node.findtext("desc"))
                    if len(desc) > 160:
                        desc = desc[:160].rstrip() + "…"
                    kinds = [(c.text or "").lower() for c in node.findall("category")]
                    film = any(k.startswith(("film", "téléfilm", "cinéma", "cinema")) for k in kinds)
                    event = {"hi": start, "hf": stop, "t": clean(node.findtext("title")), "d": desc,
                             "g": "FILM" if film else None}
                    icon = node.find("icon")
                    image = cover(icon.get("src")) if icon is not None else None
                    if image and stop > now:
                        event["c"] = image
                    events.setdefault(name, {})[start] = event
            node.clear()


def build(now):
    guide = []

    def add(country, names, events):
        for name in names:
            if events.get(name):
                guide.append({"name": name, "country": country,
                              "events": [events[name][k] for k in sorted(events[name])]})

    # el fichero semanal es grande: se descarga una sola vez para todos sus países
    files = {}
    for country, (filename, channels) in SEMANALES.items():
        events = {}
        try:
            if filename not in files:
                files[filename] = download(RIVER + filename)
            read(files[filename], channels, events, now)
        except Exception as error:
            print(country, "sin datos:", error)
        add(country, channels.values(), events)

    today = dt.datetime.fromtimestamp(now, dt.timezone.utc).date()
    for country, channels in DIARIAS.items():
        events = {}
        for offset in (-1, 0, 1):
            day = today + dt.timedelta(days=offset)
            try:
                read(download(DIARIA.format(day, country)), set(channels), events, now, by_name=True)
            except Exception as error:
                print(country, day, "no disponible:", error)
        add(country, channels, events)
    return guide


if __name__ == "__main__":
    now = time.time()
    guide = keep_previous(build(now), now)
    with open("guia-int.json", "w", encoding="utf-8") as f:
        json.dump(guide, f, ensure_ascii=False, separators=(",", ":"))
    print(len(guide), "canales internacionales")
