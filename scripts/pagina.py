#!/usr/bin/env python3
"""Genera una página web local (un solo HTML, sin internet) con el análisis completo de cada licitación.

Uso: python3 -I scripts/pagina.py <salida.html> <DIR> [<DIR> ...] [--previa anterior.html] [--drive CLAVE=URL ...]

DIR es la carpeta de trabajo de una licitación (la que contiene `salida/`). Con --previa se conservan
las licitaciones de una página anterior; si una se repite, gana la nueva. CLAVE es el nombre de la
carpeta que contiene a DIR (`trabajo/<CLAVE>/lic`).
"""
import argparse, base64, datetime as dt, hashlib, html, json, re, subprocess, sys, tempfile
from pathlib import Path

INFORMES = [("comercial", "Comercial"), ("legal", "Legal"), ("fechas", "Fechas"),
            ("cotizaciones", "Cotizaciones"), ("historial", "Historial")]
ID_MP = re.compile(r"\b\d{2,8}-\d{1,6}-[A-Z]{1,2}\d{2,3}\b")
MARCA = '<script type="application/json" id="datos">'


def pandoc(origen, formato):
    r = subprocess.run(["pandoc", "--sandbox", "-f", formato, "-t", "html", "--wrap=none",
                        "--lua-filter", str(Path(__file__).with_name("sin_html.lua")), str(origen)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise RuntimeError(f"pandoc no pudo leer {origen}: {r.stderr.strip()}")
    # Los colgroup fijan anchos pensados para la hoja impresa. Los enlaces solo pueden ser web o correo.
    h = re.sub(r"<colgroup>.*?</colgroup>", "", r.stdout, flags=re.S)
    h = re.sub(r'\shref="(?!https?://|mailto:|#)[^"]*"', "", h)
    h = re.sub(r'\sid="[^"]*"', "", h)
    return re.sub(r"<table[^>]*>", '<div class="tabla"><table>', h).replace("</table>", "</table></div>")


def celda(v):
    if v is None:
        return "<td></td>"
    if isinstance(v, bool):
        return f"<td>{'Sí' if v else 'No'}</td>"
    if isinstance(v, (int, float)):
        if isinstance(v, float) and abs(v) < 1000 and v != int(v):
            t = f"{v:.{3 if abs(v) < 10 else 2}f}".rstrip("0").rstrip(".").replace(".", ",")
        else:
            t = f"{v:,.0f}".replace(",", ".")
        return f'<td class="num">{t}</td>'
    if isinstance(v, (dt.datetime, dt.date)):
        return f"<td>{v:%d-%m-%Y}</td>"
    return f"<td>{html.escape(str(v))}</td>"


def recalcular(ruta):
    """Valores calculados por LibreOffice sobre una copia, o None si no se pudo."""
    from openpyxl import load_workbook
    with tempfile.TemporaryDirectory() as tmp:
        try:
            subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp}/perfil", "--headless", "--convert-to",
                            "xlsx", "--outdir", f"{tmp}/out", str(ruta)], capture_output=True, timeout=120, check=True)
            return load_workbook(f"{tmp}/out/{ruta.name}", data_only=True)
        except (OSError, subprocess.SubprocessError):
            return None


def planilla(ruta):
    from openpyxl import load_workbook
    valores, formulas = load_workbook(ruta, data_only=True), load_workbook(ruta)
    es_formula = lambda c: isinstance(c.value, str) and c.value.startswith("=")
    calculada = True
    if any(es_formula(c) and valores[h.title][c.coordinate].value is None
           for h in formulas.worksheets for f in h.iter_rows() for c in f):
        nuevos = recalcular(ruta)
        valores, calculada = nuevos or valores, nuevos is not None
    partes = [f"<h2>{html.escape(ruta.name)}</h2>"]
    for hoja in valores.worksheets:
        original, sin_calculo, filas = formulas[hoja.title], 0, []
        for fila in hoja.iter_rows():
            if all(c.value is None for c in fila):
                continue
            tds = []
            if len(fila) > 1 and isinstance(fila[0].value, str) and all(c.value is None for c in fila[1:]) \
                    and not any(es_formula(original[c.coordinate]) for c in fila[1:]):
                filas.append(f'<tr><td class="nota" colspan="{len(fila)}">{html.escape(fila[0].value)}</td></tr>')
                continue
            for c in fila:
                if not calculada and c.value is None and es_formula(original[c.coordinate]):
                    sin_calculo += 1
                    tds.append('<td class="falta">sin calcular</td>')
                elif isinstance(c.value, (int, float)) and "%" in (c.number_format or ""):
                    tds.append(f'<td class="num">{c.value * 100:.1f}%</td>'.replace(".", ","))
                else:
                    tds.append(celda(c.value))
            filas.append("<tr>" + "".join(tds) + "</tr>")
        partes.append(f"<h3>{html.escape(hoja.title)}</h3>")
        if sin_calculo:
            partes.append(f'<p class="falta">{sin_calculo} celdas con fórmula sin valor guardado: ábrela en Excel.</p>')
        partes.append('<div class="tabla"><table>' + "".join(filas) + "</table></div>")
    return "".join(partes)


def correos(ruta):
    out = []
    for c in json.loads(ruta.read_text(encoding="utf-8")):
        e = lambda k: html.escape(str(c.get(k) or ""))
        out.append(f"<details><summary><b>{e('proveedor')}</b> · {e('para') or 'Sin correo publicado'}</summary>"
                   f"<p><b>Asunto:</b> {e('asunto')}</p><pre>{e('cuerpo')}</pre></details>")
    return "".join(out) or "<p>Sin correos.</p>"


def titulo_de(md, patron):
    m = re.search(rf"^#+\s*(?:\d+\.\s*)?{patron}\s*:\s*(.+)$", md, re.M | re.I)
    return m.group(1).strip().strip("*") if m else None


def leer(dir_, drive):
    dir_ = Path(dir_).resolve()
    sal = dir_ / "salida"
    if not sal.is_dir():
        sys.exit(f"No existe {sal}")
    clave, textos, secciones, faltan = dir_.parent.name, {}, [], []
    exp = sal / "expediente"
    for archivo, nombre in (("00 Resumen y checklist.docx", "Resumen"),):
        if (exp / archivo).exists():
            secciones.append([nombre, pandoc(exp / archivo, "docx")])
        else:
            faltan.append(nombre)
    for base, nombre in INFORMES:
        f = sal / f"{base}.md"
        if f.exists():
            textos[base] = f.read_text(encoding="utf-8")
            secciones.append([nombre, pandoc(f, "gfm")])
        else:
            faltan.append(nombre)
    if (exp / "00 Preguntas para el foro.docx").exists():
        secciones.append(["Preguntas foro", pandoc(exp / "00 Preguntas para el foro.docx", "docx")])
    if (sal / "correos.json").exists():
        secciones.append(["Correos", correos(sal / "correos.json")])
    libros = [planilla(sal / n) for n in ("comercial.xlsx", "costos.xlsx", "historial.xlsx") if (sal / n).exists()]
    if libros:
        secciones.append(["Planillas", "".join(libros)])
    if exp.is_dir():
        items, previa = [], None
        for f in sorted(p for p in exp.rglob("*") if p.is_file()):
            carpeta = str(f.parent.relative_to(exp))
            if carpeta != previa:
                items.append(f"<h3>{'Raíz' if carpeta == '.' else html.escape(carpeta)}</h3>")
                previa = carpeta
            items.append(f'<p class="doc">{html.escape(f.name)}</p>')
        secciones.append(["Documentos", "".join(items)])
    todo = "\n".join(textos.get(k, "") for k in ("fechas", "legal", "comercial"))
    ids = ID_MP.findall(todo)
    h1 = re.search(r"^#\s+(.+)$", textos.get("comercial") or textos.get("legal") or "", re.M)
    nombre = re.sub(r"^Informe \w+:\s*", "", h1.group(1)) if h1 else clave
    fechas = json.loads((sal / "fechas.json").read_text(encoding="utf-8")) if (sal / "fechas.json").exists() else []
    return {"clave": clave, "nombre": nombre[:1].upper() + nombre[1:], "id": ids[0] if ids else None,
            "semaforo": titulo_de(textos.get("legal", ""), "Sem[aá]foro"),
            "recomendacion": titulo_de(textos.get("comercial", ""), "Recomendaci[oó]n"),
            "fechas": fechas, "faltan": faltan, "secciones": secciones, "drive": drive,
            "generado": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("salida"); ap.add_argument("dirs", nargs="+")
    ap.add_argument("--previa"); ap.add_argument("--drive", action="append", default=[])
    a = ap.parse_args()
    drives = dict(d.split("=", 1) for d in a.drive)
    if any(not u.startswith("https://drive.google.com/") for u in drives.values()):
        sys.exit("--drive espera CLAVE=https://drive.google.com/...")
    todas = {}
    if a.previa:
        t = Path(a.previa).read_text(encoding="utf-8")
        if MARCA not in t:
            sys.exit(f"{a.previa} no es una página generada por este script")
        todas = {l["clave"]: l for l in json.loads(t.split(MARCA, 1)[1].split("</script>", 1)[0])}
    for d in a.dirs:
        clave = Path(d).resolve().parent.name
        nueva = leer(d, drives.get(clave) or todas.get(clave, {}).get("drive"))
        todas[nueva["clave"]] = nueva
    plantilla = Path(__file__).with_name("pagina.html").read_text(encoding="utf-8")
    js = re.search(r"<script>(.*?)</script>", plantilla, re.S).group(1)
    sha = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    datos = json.dumps(list(todas.values()), ensure_ascii=False).replace("<", "\\u003c")
    Path(a.salida).write_text(plantilla.replace("__SHA__", sha).replace("__DATOS__", datos), encoding="utf-8")
    for l in todas.values():
        print(f"{l['nombre']} | {l['id']} | {l['semaforo']} | {l['recomendacion']} | faltan: {l['faltan'] or 'nada'}")


if __name__ == "__main__":
    main()
