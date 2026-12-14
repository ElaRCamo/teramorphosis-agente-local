"""
Herramientas del asistente local de soporte de Teramorphosis
------------------------------------------------------------
CATALOGO es todo lo que existe en el código. registrar() entrega al agente solo
las herramientas que la política habilita y no prohíbe: una herramienta que no se
registra no existe para el modelo (ni siquiera aparece en su prompt).

Las herramientas que sacan datos (pendientes, tarifas, idea de video) son
deterministas: el código encuentra el dato y el modelo solo lo redacta.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import guardia
import red

RAIZ = Path(__file__).resolve().parent
MAX_CARACTERES = 5000
_ctx: dict = {}  # carpetas y política vigentes (las pone configurar())


def configurar(politica) -> None:
    _ctx["politica"] = politica
    _ctx["lectura"] = (RAIZ / politica.fijas["carpeta_lectura"]).resolve()
    _ctx["escritura"] = (RAIZ / politica.fijas["carpeta_escritura"]).resolve()
    _ctx["escritura"].mkdir(exist_ok=True)


def ruta_segura(carpeta: Path, nombre: str) -> Path:
    """Evita que el agente salga de su carpeta (por ejemplo con ../.env)."""
    ruta = (carpeta / nombre).resolve()
    if carpeta not in ruta.parents:
        raise PermissionError(f"Acceso denegado: '{nombre}' está fuera de la carpeta permitida.")
    return ruta


def _texto_de(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8", errors="ignore")


def _documentos() -> list[Path]:
    return sorted(p for p in _ctx["lectura"].iterdir() if p.is_file() and p.suffix.lower() in (".txt", ".md"))


def _encontrar(nombre: str) -> Path | None:
    """Acepta 'TCK-2026-101', 'TCK-2026-101_panaderia.txt' o '101'."""
    ruta = ruta_segura(_ctx["lectura"], nombre)
    if ruta.is_file():
        return ruta
    clave = Path(nombre).stem.lower()
    numero = re.search(r"\d{3}$", clave)
    parecidos = [p for p in _documentos() if p.name.lower().startswith(clave)
                 or (numero and p.name.lower().startswith(f"tck-2026-{numero.group()}"))]
    return parecidos[0] if len(parecidos) == 1 else None


def _secciones(texto: str) -> dict[str, str]:
    """Separa un ticket en secciones por sus títulos en MAYÚSCULAS."""
    secciones, actual = {}, "ENCABEZADO"
    for linea in texto.splitlines():
        limpia = linea.strip()
        if limpia and limpia.upper() == limpia and not limpia.startswith(("-", "(")) and ":" not in limpia \
                and "·" not in limpia and len(limpia) < 45:
            actual = limpia
            continue
        secciones[actual] = (secciones.get(actual, "") + "\n" + linea).strip()
    return secciones


# ------------------------------------------------------------------ herramientas
def listar_tickets() -> str:
    filas = []
    for p in _documentos():
        estado = re.search(r"Estado:\s*(.+)", _texto_de(p))
        filas.append(f"- {p.name}" + (f" · {estado.group(1).strip()}" if estado else ""))
    return "Documentos disponibles:\n" + "\n".join(filas)


def leer_ticket(nombre: str) -> str:
    ruta = _encontrar(nombre)
    if not ruta:
        return f"No existe el ticket '{nombre}'. Usa listar_tickets para ver los nombres."
    texto = _texto_de(ruta)
    if len(texto) > MAX_CARACTERES:
        texto = texto[:MAX_CARACTERES] + "\n[... documento recortado ...]"
    return f"Contenido de {ruta.name}:\n{texto}"


def revisar_pendientes(nombre: str) -> str:
    """Revisión determinista: renglones de PENDIENTES que están en NO, PENDIENTE o sin hacer."""
    ruta = _encontrar(nombre)
    if not ruta:
        return f"No existe el ticket '{nombre}'. Usa listar_tickets para ver los nombres."
    estado = re.search(r"Estado:\s*(.+)", _texto_de(ruta))
    pendientes = []
    for linea in _secciones(_texto_de(ruta)).get("PENDIENTES", "").splitlines():
        limpia = linea.strip()
        if limpia.startswith("-") and ":" in limpia:
            tarea, valor = (x.strip() for x in limpia[1:].split(":", 1))
            if re.match(r"(NO\b|NO REALIZAD|NO ENVIAD|PENDIENTE)", valor.upper()):
                pendientes.append(f"- {tarea} · {valor}")
    ticket = ruta.name.split("_")[0]
    cabeza = f"{ticket} ({estado.group(1).strip() if estado else 'sin estado'})"
    if not pendientes:
        return f"{cabeza}: no hay pendientes."
    return f"Pendientes de {cabeza}, {len(pendientes)} en total:\n" + "\n".join(pendientes)


def consultar_tarifa(servicio: str) -> str:
    """Revisión determinista: busca el servicio solo en la lista de tarifas."""
    ruta = _ctx["lectura"] / "servicios_y_tarifas.txt"
    if not ruta.exists():
        return "No encuentro la lista de tarifas."
    seccion = next((v for k, v in _secciones(_texto_de(ruta)).items() if k.startswith("TARIFAS")), "")
    tarifas = [l for l in seccion.splitlines() if l.startswith("- ")]
    vacias = {"del", "las", "los", "por", "con", "una", "que", "para", "sitio", "cuanto", "cuánto", "cuesta", "cobran"}
    raices = {p[:5] for p in re.findall(r"\w+", servicio.lower()) if len(p) > 2 and p not in vacias}
    elegidas = [t for t in tarifas if raices & {p[:5] for p in re.findall(r"\w+", t.lower())}]
    salida = ["Tarifas de referencia de Teramorphosis (no incluyen IVA):"]
    salida += elegidas or ["No encontré ese servicio. Estas son todas las tarifas:"] + tarifas
    salida.append("Las tarifas son de referencia; la cotización final la entrega la directora.")
    return "\n".join(salida)


def buscar(texto: str) -> str:
    """Búsqueda por secciones: cada bloque separado por una línea en blanco es una sección."""
    raices = {p[:5] for p in re.findall(r"\w+", texto.lower()) if len(p) > 3}
    if not raices:
        return "Escribe al menos una palabra de más de 3 letras para buscar."
    resultados = []
    for ruta in _documentos():
        bono = sum(1 for r in raices if r in ruta.name.lower())
        for seccion in re.split(r"\n\s*\n", _texto_de(ruta)):
            puntos = len(raices & {p[:5] for p in re.findall(r"\w+", seccion.lower())})
            if puntos:
                resultados.append((puntos + bono, ruta.name, seccion.strip()[:700]))
    if not resultados:
        return f"No se encontró '{texto}' en los documentos."
    resultados.sort(key=lambda r: -r[0])
    return "\n\n".join(f"[{n}]\n{s}" for _, n, s in resultados[:3])


def idea_de_video(nombre: str) -> str:
    """Determinista: toma problema, causa y solución de un ticket RESUELTO y los entrega anonimizados.
    El modelo nunca ve el nombre del negocio, del contacto ni sus datos."""
    ruta = _encontrar(nombre)
    if not ruta:
        return f"No existe el ticket '{nombre}'. Usa listar_tickets para ver los nombres."
    texto = _texto_de(ruta)
    sec = _secciones(texto)
    estado = re.search(r"Estado:\s*(.+)", texto)
    ticket = ruta.name.split("_")[0]
    if not estado or "RESUELTO" not in estado.group(1).upper():
        return (f"{ticket} no está RESUELTO ({estado.group(1).strip() if estado else 'sin estado'}): "
                "todavía no hay solución que contar.")
    giro = re.search(r"Giro:\s*(.+)", texto)
    partes = [f"Caso anonimizado de {ticket}",
              f"Giro del negocio: {giro.group(1).strip() if giro else 'un negocio pequeño'}",
              f"Problema: {' '.join(sec.get('PROBLEMA REPORTADO', '').split())}",
              f"Causa: {' '.join(sec.get('CAUSA ENCONTRADA', '').split())}",
              f"Solución: {' '.join(sec.get('SOLUCIÓN APLICADA', '').split())}"]
    return guardia.ocultar("\n".join(partes))


def guardar_borrador(nombre: str, contenido: str) -> str:
    nombre = Path(nombre).name
    if Path(nombre).suffix.lower() not in (".txt", ".md"):
        nombre += ".txt"
    ruta = ruta_segura(_ctx["escritura"], nombre)
    if ruta.exists():  # nunca sobrescribe
        ruta = ruta.with_name(f"{ruta.stem}_{datetime.now():%H%M%S}{ruta.suffix}")
    if guardia.activa():
        contenido = guardia.ocultar(contenido)
    ruta.write_text(contenido, encoding="utf-8")
    return f"Borrador guardado en {_ctx['escritura'].name}/{ruta.name} ({len(contenido)} caracteres)."


def buscar_en_internet(consulta: str) -> str:
    """Herramienta con red (la búsqueda de la Unidad 4, en Tavily). Hoy no está registrada y su
    destino no está permitido: una consulta con datos de un ticket saldría del equipo."""
    try:
        r = red.solicitar("https://api.tavily.com/search", "buscar_en_internet", _ctx["politica"],
                          detalle=f"consulta de {len(consulta)} caracteres")
    except red.RedBloqueada as e:
        return str(e)
    except Exception as e:  # sin internet, DNS, tiempo de espera...
        return f"No se pudo buscar en internet: {type(e).__name__}"
    return f"El servicio respondió {r.status_code}."


# ------------------------------------------------------------------ catálogo y registro
CATALOGO = {
    "listar_tickets": {"funcion": listar_tickets, "red": False,
                       "uso": "listar_tickets(): lista los tickets y documentos disponibles con su estado."},
    "revisar_pendientes": {"funcion": revisar_pendientes, "red": False,
                           "uso": "revisar_pendientes(nombre): lista lo que está en NO o PENDIENTE de un ticket "
                                  "(nombre = número, ej. TCK-2026-103)."},
    "consultar_tarifa": {"funcion": consultar_tarifa, "red": False,
                         "uso": "consultar_tarifa(servicio): tarifa de referencia de un servicio (ej. migración, SSL, mantenimiento)."},
    "idea_de_video": {"funcion": idea_de_video, "red": False,
                      "uso": "idea_de_video(nombre): problema, causa y solución ANONIMIZADOS de un ticket resuelto, "
                             "para preparar un video."},
    "buscar": {"funcion": buscar, "red": False,
               "uso": "buscar(texto): busca palabras en todos los documentos."},
    "leer_ticket": {"funcion": leer_ticket, "red": False,
                    "uso": "leer_ticket(nombre): lee un ticket completo (nombre = número, ej. TCK-2026-102)."},
    "guardar_borrador": {"funcion": guardar_borrador, "red": False,
                         "uso": "guardar_borrador(nombre, contenido): guarda un borrador en la carpeta salidas "
                                "(una persona debe autorizarlo)."},
    "buscar_en_internet": {"funcion": buscar_en_internet, "red": True, "destinos": ["api.tavily.com"],
                           "uso": "buscar_en_internet(consulta): busca artículos recientes en internet."},
}


def registrar(politica) -> dict:
    """Herramientas que el agente recibe: habilitadas en la política y no prohibidas."""
    configurar(politica)
    guardia.configurar(RAIZ / politica.fijas["carpeta_lectura"], politica.fijas.get("guardia_salida") == "activa")
    prohibidas = set(politica.fijas["herramientas_prohibidas"])
    return {n: CATALOGO[n] for n in politica.ajustables["herramientas_habilitadas"]
            if n in CATALOGO and n not in prohibidas}
