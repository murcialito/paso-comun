// Plazos del ciclo de vida del bucket y cuenta del almacenamiento (historia #368, CA5 y CA10).
//
// 88 días en `pendientes/`: tres meses de calendario son como mínimo 89 días y R2 borra
// «typically within 24 hours» tras la caducidad, así que el borrado real nunca pasa de los
// tres meses del ADR 0058. 119 en `contacto/` por lo mismo frente a 120 días. Las órdenes de
// `infra/avisos-worker/README.md` deben usar estos mismos números (lo comprueba un test).

export const PLAZOS_DIAS = Object.freeze({ pendientes: 88, contacto: 119, limite: 1 });

// Retraso máximo del borrado de R2 tras la caducidad, en días.
export const RETRASO_BORRADO_DIAS = 1;

// Capa gratuita de almacenamiento de R2 (10 GB-mes), umbral de aviso (80 %) y reserva para
// las fotos publicadas de #370 fijada en el ADR 0076.
export const CAPA_GRATUITA_BYTES = 10 * 1e9;
export const UMBRAL_AVISO = 0.8;
export const RESERVA_PUBLICADAS_BYTES = 2.5e9;
