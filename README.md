# Licitaciones

Agentes que analizan licitaciones chilenas y arman el expediente de postulación.

Al dejar una carpeta (o un ZIP) en la carpeta LICITACIONES de Google Drive, una tarea programada la detecta y lanza:

| Agente | Entrega |
|---|---|
| `licitacion-legal` | Requisitos, causales de inadmisibilidad, garantías, multas |
| `licitacion-planificador` | Fechas clave y plan hasta el cierre |
| `licitacion-cotizaciones` | Precios de referencia y correos a proveedores (borradores) |
| `licitacion-historial` | Últimas 5 adjudicadas similares: precios, plazos y oferta ganadora |
| `licitacion-comercial` | Costos, escenarios y retorno esperado |
| `licitacion-secretario` | Anexos completados y expediente ordenado con checklist |

El expediente queda en `LICITACIONES/_EXPEDIENTES` y cada agente deja su reporte en la Ciudad de agentes.

Nada se envía, firma ni postula solo: los correos quedan como borradores y las declaraciones, precios y firmas los decide una persona.

- Flujo: `.claude/skills/procesar-licitaciones/SKILL.md`
- Agentes: `.claude/agents/`
- Extracción de texto y OCR: `scripts/extraer.py`
- Página web local con todos los análisis: `scripts/pagina.py` (plantilla `scripts/pagina.html`, filtro `scripts/sin_html.lua`)
- Adjudicaciones en Mercado Público (datos abiertos): `scripts/historial.py`

**Repositorio público:** no subir adjuntos, informes, datos de la empresa ni identificadores de Drive. `trabajo/` está en `.gitignore`.
