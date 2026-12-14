---
name: pendientes-ticket
description: Revisa un ticket de soporte y lista lo que falta, está pendiente o no se ha hecho con ese cliente.
categoria: soporte
version: 1.0
owner: Directora de Teramorphosis
origen: Teramorphosis (interna)
herramientas: [revisar_pendientes, guardar_borrador]
red: false
aprobada: true
recursos: [plantilla.md]
ejemplos:
  - "¿Qué está pendiente en el ticket TCK-2026-103?"
  - "¿Qué falta para terminar la migración de la ferretería?"
  - "Lista de pendientes del ticket de la estética"
---
# Pendientes de un ticket

1. Usa revisar_pendientes con el número del ticket, exactamente así:
   {"herramienta": "revisar_pendientes", "argumentos": {"nombre": "TCK-2026-103"}}
   Esa herramienta ya revisa el ticket renglón por renglón: no lo leas tú.
2. Responde con la lista tal como la regresó la herramienta, un pendiente por renglón.
   No agregues ni quites pendientes.
3. Si te piden guardarla, usa guardar_borrador con esa lista real y el formato de plantilla.md.
   El nombre del archivo es el número del ticket más _pendientes, por ejemplo TCK-2026-103_pendientes.txt.
4. Nunca escribas teléfonos, correos ni contraseñas del cliente.
