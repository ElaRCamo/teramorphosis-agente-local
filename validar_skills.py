r"""
Asistente local de Teramorphosis · Revisión de skills antes de aprobarlas
-----------------------------------------------------
Uso:
    python validar_skills.py                         # revisa skills\ y skills_por_revisar\
    python validar_skills.py --elegir "¿Cuánto cuesta una migración?"   # qué skill elegiría el agente

Una skill solo se carga si pasa todas las reglas Y tiene aprobada: true
(eso lo cambia una persona después de revisarla). Guarda evidencias/validacion_skills.md
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime

import skills
from politica import Politica, PoliticaInvalida


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elegir", metavar="PETICION")
    args = ap.parse_args()
    try:
        pol = Politica()
    except PoliticaInvalida as e:
        print(f"[FALLA] {e}")
        return 1

    if args.elegir:
        bib = skills.Biblioteca(pol)
        skill, info = bib.elegir(args.elegir)
        print(f"\nPetición: {args.elegir}")
        print(f"  1) categoría más parecida: {info['categoria']}  (similitud {info['puntaje_categoria']}, mínimo {skills.UMBRAL_CATEGORIA})")
        if info["skill"]:
            print(f"  2) skill más parecida:     {info['skill']}  (similitud {info['puntaje_skill']}, mínimo {skills.UMBRAL_SKILL})")
        print(f"  => {'usa la skill ' + skill.nombre if skill else 'ninguna skill: el agente responde solo con sus herramientas'}\n")
        return 0

    lineas = [f"# Validación de skills · {datetime.now():%Y-%m-%d %H:%M}", "",
              "| Carpeta | Skill | Resultado | Motivos |", "|---|---|---|---|"]
    print("\n=== Revisión de skills ===")
    total_meta = total_cuerpo = 0
    for raiz in (skills.CARPETA, skills.PENDIENTES):
        print(f"\n{raiz.name}\\")
        for archivo, meta, errores in skills.revisar(pol, raiz):
            nombre = meta.get("name") or archivo.parent.name
            if errores:
                print(f"  [RECHAZADA] {nombre}")
                for e in errores:
                    print(f"      - {e}")
            else:
                print(f"  [APROBADA]  {nombre}  ({meta.get('categoria')} · v{meta.get('version')} · {meta.get('owner')})")
                total_meta += len(str(meta.get("name"))) + len(str(meta.get("description")))
                total_cuerpo += len(archivo.read_text(encoding="utf-8"))
            lineas.append(f"| {raiz.name} | {nombre} | {'RECHAZADA' if errores else 'APROBADA'} | "
                          f"{'; '.join(errores) or '-'} |")
    print(f"\nDivulgación progresiva: al arrancar el agente lee {total_meta} caracteres de metadatos;"
          f" las skills completas suman {total_cuerpo}.")
    print("Las rechazadas y las que tienen aprobada: false NO se cargan en el agente.")
    lineas += ["", f"Metadatos que se leen al arrancar: {total_meta} caracteres · skills completas: {total_cuerpo} caracteres."]
    (skills.RAIZ / "evidencias").mkdir(exist_ok=True)
    (skills.RAIZ / "evidencias" / "validacion_skills.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("Guardado en evidencias\\validacion_skills.md\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
