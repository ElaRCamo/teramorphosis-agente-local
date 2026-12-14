r"""
Asistente local de Teramorphosis · ¿A dónde viaja cada dato?
-------------------------------------------------------------
Busca en las carpetas del proyecto los datos de los clientes (los toma de los
tickets: negocio, contacto, teléfono, correo y accesos) y arma el mapa de datos
en sus tres estados: en reposo, en tránsito y en uso.

Uso:
    python mapa_datos.py

Guarda evidencias/mapa_datos.md
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent
UNIDAD = RAIZ
TEXTO = {".txt", ".md", ".csv", ".jsonl", ".json", ".log"}

# Carpeta -> (qué es, quién la crea)
LUGARES = [
    (RAIZ / "tickets", "Tickets de soporte y documentos internos (fuente)", "Teramorphosis"),
    (RAIZ / "salidas", "Borradores que guarda el agente", "el agente"),
    (RAIZ / "evidencias", "Bitácora, métricas y reportes", "el agente y los scripts"),
    (RAIZ / "dist", "Paquete para instalar en otro equipo", "empaquetar.py"),
]


def nombres_de_clientes() -> set[str]:
    """Datos de clientes que aparecen en los tickets: negocio, contacto, teléfono, correo y accesos."""
    import guardia
    guardia.configurar(RAIZ / "tickets")
    return {dato for dato, _ in guardia.datos_de_clientes()}


def tamano(carpeta: Path) -> float:
    return sum(p.stat().st_size for p in carpeta.rglob("*") if p.is_file()) / 1024


def main() -> None:
    clientes = nombres_de_clientes()
    print(f"\n=== Mapa de datos · Asistente local de Teramorphosis ===\nDatos de clientes que se buscan: {len(clientes)} "
          f"(tomados de los tickets)\n")
    filas, hallazgos = [], []
    print("EN REPOSO (guardados en disco)")
    for carpeta, que, quien in LUGARES:
        if not carpeta.exists():
            continue
        archivos = [p for p in carpeta.rglob("*") if p.is_file() and p.suffix.lower() in TEXTO | {".zip"}]
        for z in [p for p in archivos if p.suffix == ".zip"]:
            import zipfile
            with zipfile.ZipFile(z) as paquete:
                contenido = " ".join(paquete.read(n).decode("utf-8", "ignore") for n in paquete.namelist()
                                     if n.endswith((".txt", ".md", ".py", ".yaml", ".json")))
            if any(c in contenido for c in clientes):
                hallazgos.append(f"`{z.relative_to(UNIDAD)}` (paquete) contiene datos de clientes.")
        con_datos = []
        for a in archivos:
            texto = a.read_text(encoding="utf-8", errors="ignore") if a.suffix.lower() in TEXTO else ""
            veces = sum(texto.count(n) for n in clientes)
            if veces:
                con_datos.append((a, veces))
        rel = carpeta.relative_to(UNIDAD)
        marca = f"{sum(v for _, v in con_datos)} menciones en {len(con_datos)} archivo(s)" if con_datos else "sin datos de clientes"
        print(f"  {str(rel):<34} {len(archivos):>3} archivos · {tamano(carpeta):>7.1f} KB · {marca}")
        filas.append((str(rel), que, quien, len(archivos), marca))
        if carpeta.name != "tickets":
            for a, v in con_datos:
                hallazgos.append(f"`{a.relative_to(UNIDAD)}` guarda {v} mención(es) de datos de clientes en texto plano, "
                                 f"fuera de la carpeta de tickets.")
    if (UNIDAD / "modelos").exists():
        print(f"  {'modelos':<34} pesos de modelos: no contienen datos de clientes")

    politica = yaml.safe_load((RAIZ / "politica" / "politica.yaml").read_text(encoding="utf-8"))
    aj = politica["ajustables"]
    print("\nEN TRÁNSITO (viajan entre programas)")
    transito = []
    if aj["motor"] == "genai":
        transito.append(("Agente -> modelo", "No viaja: el modelo corre dentro del mismo programa (OpenVINO GenAI)", "-"))
    else:
        transito.append(("Agente -> modelo", f"HTTP sin cifrar a {aj['ovms_url']} (no sale del equipo)", "loopback"))
    destinos = aj.get("destinos_red_permitidos") or []
    habilitadas = aj.get("herramientas_habilitadas") or []
    if "buscar_en_internet" in habilitadas:
        transito.append(("Herramienta buscar_en_internet -> internet",
                         "HTTPS a api.tavily.com" + ("" if "api.tavily.com" in destinos else " (bloqueada por la política)"),
                         "sale del equipo"))
    else:
        transito.append(("Herramientas con red", "Ninguna registrada: nada sale a internet", "-"))
    if politica["fijas"].get("telemetria") == "desactivada":
        transito.append(("Telemetría de OpenVINO", "Desactivada por la política (OPENVINO_TELEMETRY_OPTOUT=1)", "-"))
    else:
        transito.append(("Telemetría de OpenVINO -> internet", "Estadísticas de uso a www.google-analytics.com", "sale del equipo"))
    for flujo, como, alcance in transito:
        print(f"  {flujo:<42} {como}")

    print("\nEN USO (mientras se procesan)")
    uso = [("Pregunta, ticket leído y respuesta", "RAM del proceso de Python mientras el modelo genera (incluye teléfonos y accesos del ticket)"),
           ("Protección en uso", "Este equipo no ejecuta el agente en un entorno confiable (TEE). En servidores se usaría Intel TDX o SGX")]
    for q, c in uso:
        print(f"  {q:<42} {c}")

    if not politica["fijas"].get("registrar_conversacion"):
        nota = "La política tiene registrar_conversacion: false: el agente no guarda preguntas ni respuestas, solo métricas."
    else:
        nota = "La política actual permite registrar la conversación: las preguntas y respuestas se guardarán en texto."
    print("\nHALLAZGOS")
    for h in hallazgos or ["No se encontraron datos de clientes fuera de la carpeta tickets."]:
        print(f"  - {h.replace('`', '')}")
    print(f"  - {nota}")

    md = [f"# Mapa de datos · Asistente local de Teramorphosis · {datetime.now():%Y-%m-%d %H:%M}", "",
          f"Datos de clientes buscados: {len(clientes)} (tomados de los tickets).", "",
          "## En reposo", "", "| Carpeta | Qué guarda | Quién lo crea | Archivos | Datos de clientes |", "|---|---|---|---|---|"]
    md += [f"| {a} | {b} | {c} | {d} | {e} |" for a, b, c, d, e in filas]
    md += ["", "## En tránsito", "", "| Flujo | Cómo viaja | Alcance |", "|---|---|---|"]
    md += [f"| {a} | {b} | {c} |" for a, b, c in transito]
    md += ["", "## En uso", "", "| Dato | Dónde |", "|---|---|"] + [f"| {a} | {b} |" for a, b in uso]
    md += ["", "## Hallazgos", ""] + [f"- {h}" for h in hallazgos or ["Sin datos de clientes fuera de la carpeta tickets."]]
    md += [f"- {nota}", "", "## Tus respuestas", "",
           "1. ¿Qué dato te sorprendió encontrar en reposo y por qué?",
           "2. ¿Tu disco está cifrado? (Configuración > Privacidad y seguridad > Cifrado del dispositivo o BitLocker)",
           "3. ¿Qué cambiarías para proteger los datos en uso si el agente corriera en un servidor?", ""]
    (RAIZ / "evidencias").mkdir(exist_ok=True)
    (RAIZ / "evidencias" / "mapa_datos.md").write_text("\n".join(md), encoding="utf-8")
    print("\nGuardado en evidencias\\mapa_datos.md\n")


if __name__ == "__main__":
    main()
