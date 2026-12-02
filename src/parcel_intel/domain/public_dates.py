"""Fecha pública de los textos aprobados (historias #399 y #469).

Módulo hoja: solo stdlib. Lo usan el estado jurídico publicado (#399, ADR 0088) y la
anchura legal publicada (#469), que no se importan entre sí.
"""

from datetime import date


def public_day(day: date) -> str:
    """«20-05-1974»: día sin cero a la izquierda, mes con dos cifras y año."""
    return f"{day.day}-{day.month:02d}-{day.year}"
