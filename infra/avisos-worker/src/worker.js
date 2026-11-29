// Composition root del receptor de avisos (historia #368, ADR 0076).
//
// Es el único sitio donde se crean el verificador de Turnstile con la red real y los
// colaboradores con el reloj y el azar reales. El resto de módulos los reciben inyectados.

import { manejar } from "./manejador.js";
import { crearVerificador } from "./turnstile.js";

export default {
  async fetch(request, env) {
    const deps = {
      verificarTurnstile: crearVerificador(
        (url, opciones) => fetch(url, opciones),
        env.TURNSTILE_SECRETO,
        { hostname: env.HOSTNAME_TURNSTILE, accion: env.ACCION_TURNSTILE },
      ),
      ahora: () => new Date(),
      aleatorio: (n) => crypto.getRandomValues(new Uint8Array(n)),
    };
    return manejar(request, env, deps);
  },
};
