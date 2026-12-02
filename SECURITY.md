# Seguridad

Si encuentras un fallo de seguridad en Paso Común, avísanos **en privado**. No abras una issue pública ni lo comentes en una PR hasta que esté corregido.

## Cómo avisar

- **Preferido:** el botón «Report a vulnerability» de la pestaña [Security](https://github.com/murcialito/paso-comun/security) del repositorio. El aviso solo lo ven las personas responsables.
- **Alternativa:** un correo a **contacto@pasocomun.org** con el asunto «Seguridad».

Incluye qué has encontrado, cómo reproducirlo y qué impacto crees que tiene. No hace falta que esté todo pulido.

## Qué cubre

- El visor de [pasocomun.org](https://pasocomun.org) y los ficheros que publica.
- El receptor de avisos ciudadanos con foto, cuando esté en marcha.
- El backoffice de revisión.
- Los workflows de GitHub Actions y los agentes que corren en ellos: permisos, tokens, inyección de instrucciones a través de issues o PRs.
- Cualquier fuga de datos que no deberían salir: datos de titularidad, referencias catastrales o geometría de parcelas, datos personales de quien envía un aviso.

## Qué esperar

Es un proyecto voluntario, así que no podemos prometer plazos de empresa. Intentamos acusar recibo en una semana y contarte qué vamos a hacer. Cuando esté corregido, si quieres, te lo agradeceremos públicamente.

Por favor, no pruebes fallos contra datos o cuentas que no sean tuyos, ni hagas pruebas que puedan tumbar el servicio.
