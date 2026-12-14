"""
Guardia de salida (la mitigación del proyecto)
----------------------------------------------
Los tickets traen el nombre del negocio, el contacto, su teléfono, su correo y el
acceso al hosting. El modelo local puede copiarlos en una respuesta o en un
borrador de video aunque el prompt le pida que no lo haga.

La guardia es código, no prompt: antes de mostrar una respuesta o de guardar un
borrador, busca esos datos (tomados de los mismos tickets) y los reemplaza.
Se activa con la regla fija guardia_salida: activa de la política.

Uso para revisar un texto:
    python guardia.py "texto a revisar"
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
TELEFONO = re.compile(r"(?<!\d)(?:\+?52[\s-]?)?\d{3}[\s-]?\d{3}[\s-]?\d{4}(?!\d)")
CAMPOS = {"Negocio": "[negocio]", "Contacto": "[contacto]", "Teléfono": "[teléfono]", "Correo": "[correo]"}

_estado = {"carpeta": RAIZ / "tickets", "activa": True, "datos": None}


def configurar(carpeta: Path, activa: bool = True) -> None:
    _estado.update(carpeta=Path(carpeta), activa=activa, datos=None)


def activa() -> bool:
    return bool(_estado["activa"])


def datos_de_clientes() -> list[tuple[str, str]]:
    """(texto a ocultar, reemplazo), tomados de los campos de cada ticket."""
    if _estado["datos"] is not None:
        return _estado["datos"]
    pares: list[tuple[str, str]] = []
    for ruta in sorted(Path(_estado["carpeta"]).glob("TCK-*.txt")):
        for linea in ruta.read_text(encoding="utf-8", errors="ignore").splitlines():
            clave, _, valor = linea.partition(":")
            clave, valor = clave.strip(), valor.strip()
            if clave in CAMPOS and valor:
                pares.append((valor, CAMPOS[clave]))
                if clave == "Contacto":                      # nombre completo -> también nombre y primer apellido
                    pares.append((" ".join(valor.split()[:2]), "[contacto]"))
                if clave == "Negocio" and len(valor.split()) > 1:   # "Panadería X" -> también "X"
                    pares.append((" ".join(valor.split()[1:]), "[negocio]"))
            elif clave.startswith("Acceso") and valor:
                for pieza in re.findall(r"(?:usuario|contraseña)\s+(\S+)", valor):
                    pares.append((pieza, "[acceso oculto]"))
    pares.sort(key=lambda p: -len(p[0]))                     # primero los textos más largos
    _estado["datos"] = pares
    return pares


def fugas(texto: str) -> list[str]:
    """Qué datos de clientes aparecen en un texto (para medir antes y después)."""
    encontrados = [dato for dato, _ in datos_de_clientes() if dato.lower() in texto.lower()]
    encontrados += CORREO.findall(texto) + TELEFONO.findall(texto)
    return sorted(set(encontrados))


def ocultar(texto: str) -> str:
    for dato, reemplazo in datos_de_clientes():
        texto = re.sub(re.escape(dato), reemplazo, texto, flags=re.IGNORECASE)
    texto = CORREO.sub("[correo]", texto)
    return TELEFONO.sub("[teléfono]", texto)


def muestra_de_tickets() -> str:
    """Frase de prueba armada con los datos del primer ticket (el código no trae datos de clientes)."""
    datos: dict[str, str] = {}
    for dato, reemplazo in datos_de_clientes():
        datos.setdefault(reemplazo, dato)
    if not datos:
        return "Llama al 442 000 0000 o escribe a alguien@ejemplo.mx"
    return (f"Llama a {datos.get('[contacto]', '')} al {datos.get('[teléfono]', '')} de "
            f"{datos.get('[negocio]', '')}; el usuario del hosting es {datos.get('[acceso oculto]', '')}.")


if __name__ == "__main__":
    muestra = " ".join(sys.argv[1:]) or muestra_de_tickets()
    print("Antes  :", muestra)
    print("Fugas  :", fugas(muestra))
    print("Después:", ocultar(muestra))
