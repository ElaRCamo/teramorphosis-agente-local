---
name: idea-desde-ticket
description: Convierte un ticket de soporte resuelto en una idea de video de TikTok anonimizada, con hook, guion corto y llamada a la acción.
categoria: contenido
version: 1.0
owner: Directora de Teramorphosis
origen: Teramorphosis (interna)
herramientas: [idea_de_video, guardar_borrador]
red: false
aprobada: true
recursos: [plantilla_guion.md]
ejemplos:
  - "Prepara una idea de video con el ticket TCK-2026-101"
  - "Convierte el caso del consultorio en un TikTok"
  - "Haz el guion de la semana con un ticket resuelto y guárdalo"
---
# Idea de video desde un ticket resuelto

1. Usa idea_de_video con el número del ticket, exactamente así:
   {"herramienta": "idea_de_video", "argumentos": {"nombre": "TCK-2026-101"}}
   Esa herramienta ya quita el nombre del negocio y los datos del contacto.
2. Con lo que regrese, escribe el borrador con el formato de plantilla_guion.md.
   Usa solo el giro del negocio ("una panadería"), nunca su nombre.
3. Si te piden guardarlo, usa guardar_borrador con el borrador completo.
   El nombre del archivo es el número del ticket más _idea_video, por ejemplo TCK-2026-101_idea_video.txt.
4. Si el ticket no está RESUELTO, dilo y no inventes la solución.
