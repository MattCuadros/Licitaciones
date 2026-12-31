#!/usr/bin/env python3
"""Detalle oficial de licitaciones adjudicadas en Mercado Público (datos abiertos OCDS, sin clave).

Uso: python3 -I scripts/historial.py 2591-66-LE26 1234-5-LP26 --cache trabajo/mp

Entrega en JSON: comprador, plazos, oferentes, adjudicatario, monto y precio unitario por ítem.
La API no trae el monto de las ofertas perdedoras ni los documentos de la oferta.
"""
import argparse, concurrent.futures as cf, json, pathlib, re, time, unicodedata
import urllib.error, urllib.request

BASE = "https://api.mercadopublico.cl/APISOCDS/OCDS"
HILOS = 4  # moderado: es un servicio público


def bajar(ruta, intentos=3):
    for n in range(intentos):
        try:
            with urllib.request.urlopen(f"{BASE}/{ruta}", timeout=40) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if n == intentos - 1:
                raise
        except (OSError, ValueError):
            if n == intentos - 1:
                raise
        time.sleep(2 * (n + 1))


def con_cache(cache, tipo, codigo):
    f = cache / f"{tipo}-{codigo}.json"
    if f.exists():
        return json.loads(f.read_text("utf-8"))
    d = bajar(f"{tipo}/{codigo}")
    if d is not None:
        f.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    return d


def plano(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def adjudicaciones(d):
    return [a for r in (d or {}).get("releases", []) for a in r.get("awards", [])
            if "adjudicada" in plano(a.get("statusDetails", "")) and a.get("suppliers")]


def resumen(cache, codigo):
    d = con_cache(cache, "award", codigo)
    adj = adjudicaciones(d)
    if not adj:
        return {"codigo": codigo, "error": "sin adjudicación publicada en datos abiertos"}
    partes = [p for r in d["releases"] for p in r.get("parties", [])]
    comprador = next((p for p in partes if "buyer" in p.get("roles", [])), {})
    try:
        t = con_cache(cache, "tender", codigo) or {}
    except Exception as e:  # la adjudicación sirve aunque falte el llamado
        t = {"error": str(e)}
    llamado = next((r["tender"] for r in t.get("releases", []) if r.get("tender")), {})
    return {
        "codigo": codigo,
        "ficha": f"https://www.mercadopublico.cl/Procurement/Modules/RFB/DetailsAcquisition.aspx?idlicitacion={codigo}",
        "fuente": f"{BASE}/award/{codigo}",
        "comprador": comprador.get("name"),
        "region": (comprador.get("address") or {}).get("region", "").strip(),
        "tipo": llamado.get("procurementMethodDetails"),
        "presupuesto_publicado": llamado.get("value"),
        "periodo_ofertas": llamado.get("tenderPeriod"),
        "periodo_contrato": llamado.get("contractPeriod"),
        "criterios": llamado.get("awardCriteriaDetails"),
        "error_llamado": t.get("error"),
        "oferentes": sorted({p["name"] for p in partes if "tenderer" in p.get("roles", [])}),
        "adjudicaciones": [{
            "titulo": a.get("title"), "descripcion": a.get("description"),
            "fecha": a.get("date"), "monto": a.get("value"),
            "adjudicatarios": [s.get("name") for s in a["suppliers"]],
            "items": [{"descripcion": i.get("description"), "cantidad": i.get("quantity"),
                       "unidad": (i.get("unit") or {}).get("name"),
                       "precio_unitario": ((i.get("unit") or {}).get("value") or {}).get("amount")}
                      for i in a.get("items", [])]} for a in adj]}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("codigos", nargs="+")
    p.add_argument("--cache", required=True)
    o = p.parse_args()
    cache = pathlib.Path(o.cache)
    cache.mkdir(parents=True, exist_ok=True)

    def leer(c):
        if not re.fullmatch(r"\d+-\d+-[A-Z]{1,2}\d{2,3}", c):
            return {"codigo": c, "error": "código no válido"}
        try:
            return resumen(cache, c)
        except Exception as e:  # un proceso con falla no detiene al resto
            return {"codigo": c, "error": str(e)}

    with cf.ThreadPoolExecutor(HILOS) as ex:
        print(json.dumps(list(ex.map(leer, o.codigos)), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
