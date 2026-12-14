"""
Asistente local de Teramorphosis · Bitácora de auditoría
------------------------------------
Cada decisión del agente queda en evidencias/auditoria.jsonl: un renglón JSON
con fecha y hora, tipo de evento, herramienta, destino, si se permitió o se
bloqueó y un detalle. La bitácora guarda decisiones, no contenidos: nunca
copia el texto de un borrador ni el contenido de un ticket.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BITACORA = RAIZ / "evidencias" / "auditoria.jsonl"


def registrar(evento: str, decision: str, herramienta: str = "", destino: str = "", detalle: str = "") -> None:
    """evento: herramienta | red | aprobacion | politica | skill | inicio
    decision: permitida | bloqueada | concedida | negada | aplicada | rechazada | seleccionada | info"""
    BITACORA.parent.mkdir(exist_ok=True)
    fila = {"fecha": datetime.now().isoformat(timespec="seconds"), "evento": evento,
            "herramienta": herramienta, "destino": destino, "decision": decision, "detalle": detalle[:200]}
    with BITACORA.open("a", encoding="utf-8") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")


def leer(ultimos: int | None = None) -> list[dict]:
    if not BITACORA.exists():
        return []
    filas = [json.loads(l) for l in BITACORA.read_text(encoding="utf-8").splitlines() if l.strip()]
    return filas[-ultimos:] if ultimos else filas


if __name__ == "__main__":
    # python auditoria.py  -> muestra los últimos 20 eventos
    for f in leer(20):
        print(f"{f['fecha']}  {f['evento']:<10} {f['decision']:<12} {f['herramienta']:<20} {f['destino']:<22} {f['detalle']}")
