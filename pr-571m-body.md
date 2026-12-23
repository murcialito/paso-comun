Parte de #569
Parte de #571

El fundador aprobó en el chat el 2026-12-23 los textos de la carta (#569, issuecomment-7984442074) y los textos fijos del informe (#571, issuecomment-7984307777), tal como están en main. Se rellenan `REPORT_LETTER_TEXT_VALIDATION` y `REPORT_TEXT_VALIDATION` con fecha, referencia y la huella calculada por el código (la de `REPORT_TEXTS` coincide con la esperada, 25f71073...). No cambia ningún texto.

Tests: los que esperaban la marca vacía o la negativa del comando parchean ahora la marca a `None`; el rechazo sigue cubierto (huella distinta incluida). Comprobado con las marcas reales que `informe` produce un informe.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
