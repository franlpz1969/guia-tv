"""Descarga la guía de TDTChannels y genera guia.json para la página."""
import json
import re
import sys
import time
import urllib.request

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
    with open("guia.json", "w", encoding="utf-8") as f:
        json.dump(guide, f, ensure_ascii=False, separators=(",", ":"))
    print(len(guide), "canales")


if __name__ == "__main__":
    main()
