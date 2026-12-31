#!/usr/bin/env python3
"""Extrae texto de los adjuntos de una licitación (PDF, Word, Excel, imágenes, comprimidos).

Uso: python3 -I scripts/extraer.py <carpeta_entrada> <carpeta_salida>

Deja <salida>/originales (nombres legibles), <salida>/texto (un .txt por archivo)
e <salida>/indice.json. No modifica la entrada.
"""
import json, pathlib, re, shutil, subprocess, sys, tempfile

COMPRIMIDOS = {".zip", ".rar", ".7z"}
OFFICE = {".doc", ".docx", ".odt", ".rtf"}
PLANILLAS = {".xls", ".xlsx", ".ods"}
IMAGENES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
MIN_CHARS_PAGINA = 80  # bajo esto la página se trata como escaneada
MAX_COMPRIMIDOS = 5  # niveles de comprimidos anidados


def correr(*cmd, timeout=600):
    return subprocess.run([str(c) for c in cmd], capture_output=True, timeout=timeout)


def nombre_legible(nombre):
    """Repara nombres en CP437/CP850 que unar deja como %f3, %e0, etc."""
    def tramo(m):
        crudo = bytes.fromhex(m.group(0).replace("%", ""))
        try:
            return crudo.decode("utf-8")
        except UnicodeDecodeError:
            return crudo.decode("cp850", "replace")
    limpio = re.sub(r"(?:%[0-9a-fA-F]{2})+", tramo, nombre)
    return re.sub(r'[/\\\x00-\x1f]', "_", limpio)


def ocr(img):
    r = correr("tesseract", img, "-", "-l", "spa")
    return r.stdout.decode("utf-8", "replace")


def texto_pdf(ruta):
    r = correr("pdftotext", "-layout", ruta, "-")
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or "pdftotext falló")
    paginas = r.stdout.decode("utf-8", "replace").split("\f")
    if paginas and not paginas[-1].strip():
        paginas.pop()
    salida, con_ocr = [], []
    for n, t in enumerate(paginas, 1):
        if len(re.sub(r"\s", "", t)) < MIN_CHARS_PAGINA:
            with tempfile.TemporaryDirectory() as d:
                correr("pdftoppm", "-r", "200", "-f", n, "-l", n, "-png", ruta, f"{d}/p")
                leido = "".join(ocr(i) for i in sorted(pathlib.Path(d).glob("*.png")))
            if len(leido.strip()) > len(t.strip()):
                t = leido
                con_ocr.append(n)
        salida.append(f"[[página {n}]]\n{t}")
    return "\n".join(salida), {"paginas": len(paginas), "paginas_ocr": con_ocr}


def convertir(ruta, formato):
    with tempfile.TemporaryDirectory() as d:
        r = correr("soffice", "--headless", f"-env:UserInstallation=file://{d}/perfil",
                   "--convert-to", formato, "--outdir", d, ruta)
        hechos = [p for p in pathlib.Path(d).iterdir() if p.is_file()]
        if not hechos:
            raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or "soffice no convirtió")
        return hechos[0].read_bytes()


def texto_office(ruta):
    if ruta.suffix.lower() == ".docx":
        r = correr("pandoc", "-f", "docx", "-t", "markdown", "--wrap=none", ruta)
        if r.returncode == 0:
            return r.stdout.decode("utf-8", "replace"), {}
    with tempfile.TemporaryDirectory() as d:
        pdf = pathlib.Path(d) / "x.pdf"
        pdf.write_bytes(convertir(ruta, "pdf"))
        return texto_pdf(pdf)


def texto_planilla(ruta):
    import openpyxl
    with tempfile.TemporaryDirectory() as d:
        if ruta.suffix.lower() != ".xlsx":
            nueva = pathlib.Path(d) / "x.xlsx"
            nueva.write_bytes(convertir(ruta, "xlsx"))
            ruta = nueva
        libro = openpyxl.load_workbook(ruta, data_only=False)
    out = []
    for h in libro:
        out.append(f"[[hoja {h.title}]]")
        for fila in h.iter_rows():
            celdas = [f"{c.coordinate}={c.value}" for c in fila if c.value is not None]
            if celdas:
                out.append(" | ".join(celdas))
    return "\n".join(out), {"hojas": len(libro.sheetnames)}


def reunir(entrada, destino, nivel=0):
    """Copia a destino con nombres legibles, abriendo comprimidos. Devuelve errores."""
    errores = []
    for p in sorted(entrada.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        rel = p.relative_to(entrada)
        dst = destino.joinpath(*[nombre_legible(x) for x in rel.parts])
        if p.suffix.lower() in COMPRIMIDOS:
            if nivel >= MAX_COMPRIMIDOS:
                errores.append({"archivo": str(rel), "error": "demasiados comprimidos anidados"})
                continue
            with tempfile.TemporaryDirectory() as d:
                r = correr("unar", "-q", "-D", "-o", d, p)
                if r.returncode:
                    detalle = (r.stderr or r.stdout).decode("utf-8", "replace").strip()
                    errores.append({"archivo": str(rel), "error": detalle or "no se pudo abrir"})
                errores += reunir(pathlib.Path(d), dst.with_suffix(""), nivel + 1)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        n = 2
        while dst.exists():
            dst = dst.with_name(f"{dst.stem} ({n}){dst.suffix}")
            n += 1
        shutil.copyfile(p, dst)
    return errores


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    entrada, salida = map(pathlib.Path, sys.argv[1:])
    if not entrada.is_dir():
        sys.exit(f"No existe la carpeta {entrada}")
    if salida.exists() and any(salida.iterdir()):
        sys.exit(f"{salida} no está vacía")
    orig, texto = salida / "originales", salida / "texto"
    orig.mkdir(parents=True), texto.mkdir()
    indice = [dict(e, estado="error") for e in reunir(entrada, orig)]
    for p in sorted(x for x in orig.rglob("*") if x.is_file()):
        rel, ext = p.relative_to(orig), p.suffix.lower()
        item = {"archivo": str(rel), "bytes": p.stat().st_size}
        try:
            if ext == ".pdf":
                t, extra = texto_pdf(p)
            elif ext in OFFICE:
                t, extra = texto_office(p)
            elif ext in PLANILLAS:
                t, extra = texto_planilla(p)
            elif ext in IMAGENES:
                t, extra = ocr(p), {"ocr": True}
            elif ext in {".txt", ".csv", ".md"}:
                t, extra = p.read_text("utf-8", "replace"), {}
            else:
                item.update(estado="sin_texto", nota=f"formato {ext or 'sin extensión'} no soportado")
                indice.append(item)
                continue
            f = texto / (str(rel).replace("/", "__") + ".txt")
            f.write_text(t, "utf-8")
            estado = "ok" if t.strip() else "vacio"
            item.update(estado=estado, texto=str(f.relative_to(salida)), caracteres=len(t), **extra)
        except Exception as e:  # un adjunto malo no detiene al resto
            item.update(estado="error", error=str(e)[:300])
        indice.append(item)
    (salida / "indice.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(indice, ensure_ascii=False, indent=1))
    if not any(i.get("estado") == "ok" for i in indice):
        sys.exit("Ningún adjunto entregó texto")


if __name__ == "__main__":
    main()
