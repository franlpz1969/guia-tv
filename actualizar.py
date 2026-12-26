"""Descarga la guía de TDTChannels y genera guia.json para la página."""
import gzip
import json
import re
import sys
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

URL = "https://www.tdtchannels.com/epg/TV.json"
# Canales que se muestran de entrada: nombre visible -> identificador en TDTChannels
PRINCIPALES = {
    "La 1": "La1.TV",
    "La 2": "La2.TV",
    "Cuatro": "Cuatro.TV",
    "Telecinco": "Telecinco.TV",
    "FDF": "FDF.TV",
    "Energy": "Energy.TV",
    "Divinity": "Divinity.TV",
    "24 Horas": "24Horas.TV",
    "GOL": "GOL.TV",
    "Boing": "Boing.TV",
    "Clan": "Clan.TV",
    "Canal Sur": "CanalSurA.TV",
    "Aragón TV": "AragonTV.TV",
    "TV3": "TV3.TV",
    "Telemadrid": "Telemadrid.TV"
}


def clean(text):
    return (text or "").replace("<", "‹").replace(">", "›").replace('"', "”")


MOVISTAR = "https://www.movistarplus.es/recorte/n/caratula5/"


def cover(url):
    """Carátula del programa; el prefijo más repetido se abrevia con ~ para aligerar el fichero."""
    url = url or ""
    if not re.fullmatch(r"https://[^\s\"'<>]+", url):
        return None
    return "~" + url[len(MOVISTAR):] if url.startswith(MOVISTAR) else url


def build(source, now):
    names = {v: k for k, v in PRINCIPALES.items()}
    guide, seen = [], set()
    for channel in source:
        extra = channel["name"] not in names
        name = names.get(channel["name"]) or clean(re.sub(r"\.TV$", "", channel["name"]).replace("_", " "))
        events = []
        for e in channel["events"]:
            if e["hf"] <= now - 6 * 3600:
                continue
            desc = clean(e.get("d"))
            if extra and len(desc) > 160:
                desc = desc[:160].rstrip() + "…"
            event = {"hi": int(e["hi"]), "hf": int(e["hf"]), "t": clean(e["t"]), "d": desc, "g": e.get("g")}
            image = cover(e.get("c"))
            if image and e["hf"] > now:
                event["c"] = image
            events.append(event)
        if events and name not in seen:
            seen.add(name)
            guide.append({"name": name, "events": sorted(events, key=lambda e: e["hi"])})
    return guide


# Segunda fuente, solo para alargar la guía hasta unos 7 días
EXTRA_URL = "https://raw.githubusercontent.com/davidmuma/EPG_dobleM/master/guiatv_color.xml.gz"
# Nombre en la página (normalizado) -> canal en EPG_dobleM
AMPLIAR = {
    "la1": "La 1 HD", "la2": "La 2", "antena3": "Antena 3 HD", "cuatro": "Cuatro HD",
    "telecinco": "Telecinco HD", "lasexta": "La Sexta HD", "fdf": "Factoría de Ficción",
    "energy": "Energy", "divinity": "Divinity", "bemad": "Be Mad", "neox": "Neox", "nova": "Nova",
    "mega": "Mega", "dmax": "DMAX", "13": "TRECE", "trece": "TRECE", "atreseries": "Atreseries",
    "tdp": "Teledeporte", "teledeporte": "Teledeporte", "24horas": "24 Horas", "boing": "Boing",
    "clan": "Clan", "canalsur": "Canal Sur Andalucía", "aragontv": "Aragón TV", "tv3": "TV3CAT Catalunya",
    "telemadrid": "Telemadrid",
}
GENEROS = (("cine", "FILM"), ("series", "SERIES"), ("deporte", "SPORTS"), ("sports", "SPORTS"),
           ("football", "SPORTS"), ("infantil", "KIDS"), ("documental", "DOCUMENTARY"),
           ("informa", "NEWS"), ("música", "MUSIC"), ("entretenimiento", "ENTERTAINMENT"),
           ("programa", "ENTERTAINMENT"))


def key(name):
    plain = unicodedata.normalize("NFD", name.lower())
    return re.sub(r"[^a-z0-9]", "", plain)


def plain_text(text):
    """Quita las marcas de color y la línea de país que trae la segunda fuente."""
    text = re.sub(r"\[/?COLOR[^\]]*\]", "", text or "")
    text = re.sub(r"·\s*País:.*", "", text)
    return clean(" ".join(text.split()).lstrip("· "))


def title_key(title):
    return key(re.sub(r"\s+T\d+\b.*", "", title))


def add_logos(guide, root):
    icons = {c.get("id"): c.find("icon").get("src") for c in root.findall("channel") if c.find("icon") is not None}
    for channel in guide:
        url = icons.get(AMPLIAR.get(key(channel["name"])), "")
        if re.fullmatch(r"https://[^\s\"'<>]+", url):
            channel["logo"] = url


def annotate(guide, root):
    """Añade nota (n) y año (y) a los programas cuyo título aparece en la segunda fuente."""
    known = {}
    for p in root.iter("programme"):
        rating = re.match(r"(\d+(?:\.\d+)?)/10", p.findtext("star-rating/value") or "")
        year = re.search(r"cadetblue\](\d{4})\[", p.findtext("sub-title") or "")
        info = {}
        if rating and float(rating[1]) > 0:
            info["n"] = float(rating[1])
        if year:
            info["y"] = int(year[1])
        people = re.findall(r"(?:Dirección|Reparto):\[/COLOR\]\s*([^\n\[]+)", p.findtext("desc") or "")
        if people:
            info["a"] = clean(" ".join(people).strip())[:200]
        if info:
            known.setdefault(title_key(plain_text(p.findtext("title"))), {}).update(info)
    for channel in guide:
        for event in channel["events"]:
            event.update(known.get(title_key(event["t"]), {}))


# Canales que TDTChannels no trae: su programación sale entera de la segunda fuente
ATRESMEDIA = ("Antena 3", "laSexta", "Neox", "Nova", "Mega")


def add_missing(guide, root, now):
    """Crea los canales de Atresmedia que falten con lo que emiten ahora y en los próximos días."""
    have = {key(c["name"]) for c in guide}
    for name in ATRESMEDIA:
        if key(name) in have:
            continue
        events, end = [], 0
        programmes = [p for p in root.iter("programme") if p.get("channel") == AMPLIAR[key(name)]]
        for p in sorted(programmes, key=lambda p: p.get("start")):
            start, stop = times(p)
            if stop <= max(end, now - 6 * 3600) or start > now + 8 * 86400:
                continue
            events.append(to_event(p, max(start, end), stop, 600))
            end = stop
        if events:
            guide.append({"name": name, "events": events})


def times(p):
    return [int(datetime.strptime(p.get(a), "%Y%m%d%H%M%S %z").timestamp()) for a in ("start", "stop")]


def to_event(p, start, stop, limit):
    desc = plain_text(p.findtext("desc"))
    if len(desc) > limit:
        desc = desc[:limit].rstrip() + "…"
    category = (p.findtext("category") or "").lower()
    event = {"hi": start, "hf": stop, "t": plain_text(p.findtext("title")), "d": desc,
             "g": next((g for word, g in GENEROS if category.startswith(word)), None)}
    icon = p.find("icon")
    image = cover(icon.get("src")) if icon is not None else None
    if image:
        event["c"] = image
    return event


def extend(guide, root, now):
    """Añade a cada canal los programas posteriores al último de la fuente principal."""
    wanted = {}
    for channel in guide:
        source_id = AMPLIAR.get(key(channel["name"]))
        if source_id:
            wanted.setdefault(source_id, []).append(channel)
    found = {}
    for p in root.iter("programme"):
        if p.get("channel") in wanted:
            found.setdefault(p.get("channel"), []).append(p)
    added = 0
    for source_id, programmes in found.items():
        for channel in wanted[source_id]:
            end = max(e["hf"] for e in channel["events"])
            for p in sorted(programmes, key=lambda p: p.get("start")):
                start, stop = times(p)
                if start < end - 600 or stop <= max(end, now) or start > now + 8 * 86400:
                    continue
                event = to_event(p, max(start, end), stop, 160)
                channel["events"].append(event)
                end = stop
                added += 1
    return added


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf-8") as f:
            source = json.load(f)
    else:
        request = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            source = json.load(response)
    guide = build(source, time.time())
    missing = set(PRINCIPALES) - {c["name"] for c in guide}
    if len(missing) > len(PRINCIPALES) / 2:
        sys.exit("La guía descargada está incompleta; no se publica.")
    try:  # si la segunda fuente falla, se publica la guía principal sola
        request = urllib.request.Request(EXTRA_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=90) as response:
            root = ET.fromstring(gzip.decompress(response.read()))
        add_missing(guide, root, time.time())
        print(extend(guide, root, time.time()), "programas añadidos para los días siguientes")
        annotate(guide, root)
        add_logos(guide, root)
    except Exception as error:
        print("No se ha podido ampliar la guía:", error)
    with open("guia.json", "w", encoding="utf-8") as f:
        json.dump(guide, f, ensure_ascii=False, separators=(",", ":"))
    print(len(guide), "canales")


if __name__ == "__main__":
    main()
