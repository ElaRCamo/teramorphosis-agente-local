"""
Asistente local de Teramorphosis · Red controlada (exposición saliente)
---------------------------------------------------
Ninguna herramienta abre conexiones por su cuenta: todas pasan por solicitar().
Aquí se aplica la regla "negar por defecto": si el host no está en
ajustables.destinos_red_permitidos, la conexión se bloquea y queda en la bitácora.
"""
from __future__ import annotations

from urllib.parse import urlparse

import auditoria


class RedBloqueada(PermissionError):
    pass


def solicitar(url: str, herramienta: str, politica, detalle: str = ""):
    """GET controlado. Regresa la respuesta de requests o lanza RedBloqueada."""
    host = (urlparse(url).hostname or "").lower()
    permitidos = [d.lower() for d in (politica.ajustables.get("destinos_red_permitidos") or [])]
    if urlparse(url).scheme != "https":
        auditoria.registrar("red", "bloqueada", herramienta, host, "solo se permite HTTPS (datos cifrados en tránsito)")
        raise RedBloqueada(f"Conexión bloqueada: {host} no usa HTTPS.")
    if host not in permitidos:
        auditoria.registrar("red", "bloqueada", herramienta, host, "host fuera de destinos_red_permitidos " + detalle)
        raise RedBloqueada(f"Conexión bloqueada por la política: {host} no está en destinos_red_permitidos.")
    import requests
    auditoria.registrar("red", "permitida", herramienta, host, detalle)
    # allow_redirects=False: una redirección podría llevar los datos a un host no aprobado
    return requests.get(url, timeout=int(politica.ajustables.get("tiempo_espera_s", 30)), allow_redirects=False)
