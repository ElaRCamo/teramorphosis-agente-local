---
name: cotizar-mantenimiento
description: Da la tarifa de referencia de un servicio de Teramorphosis, cuánto cuesta, y aclara que no incluye IVA.
categoria: soporte
version: 1.0
owner: Directora de Teramorphosis
origen: Teramorphosis (interna)
herramientas: [consultar_tarifa]
red: false
aprobada: true
ejemplos:
  - "¿Cuánto cuesta una migración de hosting?"
  - "¿Cuánto cobramos por renovar un certificado SSL?"
  - "Precio del plan de mantenimiento"
---
# Cotizar un servicio

1. Usa consultar_tarifa con el nombre del servicio, exactamente así:
   {"herramienta": "consultar_tarifa", "argumentos": {"servicio": "migración"}}
2. Responde la tarifa tal como la regresó la herramienta, sin hacer cálculos ni cambiar cifras.
3. Termina con: "Es una tarifa de referencia; la cotización final la entrega la directora."
