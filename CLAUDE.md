# Licitaciones
- Para procesar licitaciones usa la skill `procesar-licitaciones`.
- El repositorio es público: nunca subas adjuntos, informes, datos de la empresa, IDs de Drive ni cuentas de correo.
- Herramientas del sistema: `tesseract` (spa), `unar`, `qpdf`, `pdftotext`, `soffice`, `pandoc`.
- Probar la extracción: `python3 -I scripts/extraer.py <entrada> <salida>`.
- Probar el historial: `python3 -I scripts/historial.py 5041-5-LE26 --cache trabajo/mp`.
- Página de análisis: `python3 -I scripts/pagina.py trabajo/Licitaciones.html trabajo/<origen>/lic`. Contiene precios y márgenes: no se sube al repositorio.
