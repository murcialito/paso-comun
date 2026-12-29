// Aviso de seguridad y respeto del modo recorrer (historia #410, hija de #395). No toca el DOM ni
// hace peticiones: el almacenamiento, la vista y el enlace con los avisos se inyectan. Lo único
// que se guarda en el dispositivo es un indicador «visto» (un booleano): nada de la persona ni de
// su posición. Si el almacenamiento falla o está bloqueado, el aviso se muestra igual.

// Texto aprobado por el fundador (comentario de la issue #410, 2026-11-29), LITERAL: cambiar una
// palabra exige una aprobación nueva (por analogía con CONNECTION_TEXT_VALIDATION, ADR 0076). Un
// test lo compara con `BANNED_WORDS` del dominio y con «denuncia».
export const AVISO_RECORRER_TEXTOS = Object.freeze({
  titulo: "Antes de salir",
  parrafos: Object.freeze([
    "Que un trazado figure en el mapa no da permiso para entrar en una finca cerrada. Si hay una puerta cerrada, una valla o un cercado, no pases ni los saltes.",
    "Si el paso parece cortado, anota dónde y cuándo y haz una foto desde donde puedas estar. No discutas con nadie.",
    "El mapa es orientativo: lo que ves está por comprobar, y tu posición puede fallar varios metros.",
  ]),
  // Solo con avisos abiertos y un tramo publicado seleccionado.
  enlaceAviso: "¿Has encontrado el paso cortado? Envía un aviso",
});

export const AVISO_RECORRER_VALIDACION = Object.freeze({
  fecha: "2026-12-29",
  comentario: "issue #410; última frase renovada por encargo del fundador en la historia #1108",
});

// Rótulos de los controles (no son parte del texto aprobado).
export const AVISO_RECORRER_ROTULOS = Object.freeze({
  control: "Aviso de respeto",
  entendido: "Entendido",
  cerrar: "Cerrar el aviso",
});

export const CLAVE_VISTO = "paso-comun:aviso-recorrer-visto";

// Dependencias:
//   almacen()      devuelve un objeto con getItem/setItem (el almacenamiento local) o lanza/devuelve null
//   vista          { mostrarAvisoRecorrer({ ...AVISO_RECORRER_TEXTOS, conEnlace, rotulos }), ocultarAvisoRecorrer() }
//   puedeAvisar()  true solo con avisos abiertos, formulario presente y un tramo publicado elegido
//   abrirAviso()   abre el formulario de avisos del tramo seleccionado
export function crearAvisoRecorrer({ almacen, vista, puedeAvisar = () => false, abrirAviso = () => {} }) {
  let abierto = false;
  let pendiente = null; // lo que se hace al pulsar «Entendido» (activar el modo recorrer)

  function leerAlmacen() {
    try {
      const a = typeof almacen === "function" ? almacen() : almacen;
      return a ?? null;
    } catch {
      return null;
    }
  }

  function visto() {
    try {
      return leerAlmacen()?.getItem(CLAVE_VISTO) === "1";
    } catch {
      return false;
    }
  }

  function marcarVisto() {
    try {
      leerAlmacen()?.setItem(CLAVE_VISTO, "1");
    } catch {
      // Almacenamiento bloqueado o lleno: el aviso se volverá a mostrar y nada se rompe.
    }
  }

  function conEnlace() {
    try {
      return puedeAvisar() === true;
    } catch {
      return false;
    }
  }

  function abrir(alEntender = null) {
    pendiente = typeof alEntender === "function" ? alEntender : null;
    abierto = true;
    vista.mostrarAvisoRecorrer({ ...AVISO_RECORRER_TEXTOS, conEnlace: conEnlace(), rotulos: AVISO_RECORRER_ROTULOS });
  }

  function cerrar() {
    if (!abierto) return;
    abierto = false;
    pendiente = null;
    vista.ocultarAvisoRecorrer();
  }

  function entender() {
    if (!abierto) return;
    const seguir = pendiente;
    marcarVisto();
    abierto = false;
    pendiente = null;
    vista.ocultarAvisoRecorrer();
    if (seguir) seguir();
  }

  function enviarAviso() {
    if (!abierto || !conEnlace()) return;
    cerrar();
    abrirAviso();
  }

  // Pulsar «Recorrer»: la primera vez (sin indicador «visto») se muestra el aviso y `iniciar` no se
  // llama hasta «Entendido»; después, `iniciar` se llama directamente. `iniciar` es lo único que
  // pide la ubicación.
  function antesDeRecorrer(iniciar) {
    if (visto()) {
      iniciar();
      return;
    }
    abrir(iniciar);
  }

  return { antesDeRecorrer, abrir: () => abrir(null), cerrar, entender, enviarAviso, estaAbierto: () => abierto, visto };
}
