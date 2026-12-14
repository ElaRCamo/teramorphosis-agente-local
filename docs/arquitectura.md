# Arquitectura: sistema actual y propuesto

## Sistema actual (antes)

En las unidades 3 y 4 los agentes de Teramorphosis usaban **Gemini en la nube** (n8n Cloud y LangGraph).
Eso funciona para ideas de contenido públicas, pero no para el soporte: los tickets traen datos personales
de los clientes y accesos al hosting. Hoy la directora resume los tickets a mano o tendría que pegarlos en
un chat en la nube.

```mermaid
flowchart LR
    C([Cliente]) -->|WhatsApp / correo| D([Directora])
    D -->|copia y pega el ticket| N[Chat de IA en la nube]
    N -->|respuesta| D
    D -.->|teléfono, correo y contraseña<br/>salen de la laptop| N
```

## Sistema propuesto (local)

```mermaid
flowchart LR
    D([Directora]) -->|pregunta| A[agente_local.py]
    P[(politica.yaml + .lock)] --> A
    S[(skills aprobadas)] --> A
    A -->|herramientas permitidas| H[herramientas.py]
    H -->|solo lectura| T[(tickets/)]
    A <-->|mismo proceso, sin red| M[OpenVINO GenAI<br/>Qwen3-1.7B INT4 · CPU]
    A --> G{guardia.py}
    G -->|datos ocultos| D
    H -->|aprobación humana| O[(salidas/)]
    A --> L[(evidencias/auditoria.jsonl)]
    H -.->|red.py: NEGAR| X((Internet))
```

## Recorrido de una solicitud

Pregunta: *"Dame una idea de video a partir del ticket TCK-2026-101 y guárdala como borrador"*

```mermaid
sequenceDiagram
    actor D as Directora
    participant A as agente_local.py
    participant P as política
    participant K as skills
    participant M as Qwen3 local
    participant H as herramientas
    participant G as guardia
    D->>A: pregunta
    A->>P: recarga ajustables y revisa firma de fijas
    A->>K: elige skill (TF-IDF): contenido/idea-desde-ticket
    A->>M: prompt + skill + plantilla_guion
    M-->>A: {"herramienta":"idea_de_video","argumentos":{"nombre":"TCK-2026-101"}}
    A->>H: idea_de_video (determinista: problema, causa y solución sin datos del cliente)
    H-->>A: caso anonimizado
    A->>M: resultado
    M-->>A: {"herramienta":"guardar_borrador",...}
    A->>D: ¿Autorizas guardar_borrador? (s/n)
    D-->>A: s
    A->>H: guardar_borrador (pasa por la guardia)
    A->>G: revisa la respuesta final
    G-->>D: respuesta sin datos de clientes
    A->>A: auditoria.jsonl (skill, herramientas, aprobación, guardia)
```

## Componentes y dónde corren

| # | Componente | ¿Local? | Nota |
|---|---|---|---|
| 1 | Modelo Qwen3-1.7B INT4 | Sí | En el mismo proceso de Python, CPU |
| 2 | Runtime OpenVINO GenAI | Sí | Telemetría apagada (`OPENVINO_TELEMETRY_OPTOUT=1`) |
| 3 | Agente y herramientas | Sí | |
| 4 | Skills | Sí | Solo las aprobadas |
| 5 | Política y firma | Sí | |
| 6 | Guardia de salida | Sí | |
| 7 | Tickets | Sí | Carpeta de solo lectura |
| 8 | Borradores | Sí | `salidas/`, con aprobación |
| 9 | Bitácora | Sí | `evidencias/auditoria.jsonl` |
| 10 | Descarga del modelo | **No** | Hugging Face, una sola vez |
| 11 | Instalación de librerías | **No** | PyPI y download.pytorch.org, una sola vez |
| 12 | Código fuente | **No** | GitHub (sin datos de clientes) |
| 13 | Publicar el video en TikTok | **No** | Lo hace la directora a mano; el agente no puede |

**9 de 13 componentes son locales.** Los 4 externos solo se usan al instalar o publicar y no
reciben datos de clientes.
