/** Rango de fechas cubierto por un archivo importado (ISO YYYY-MM-DD). */
export interface RangoImportacion {
  desde: string;
  hasta: string;
}

/**
 * Registro de lo importado. `desde` y `hasta` son acumulados (cubren todas las
 * importaciones, no solo la última), mientras que `importadoEl` y `fileName` son
 * los de la más reciente.
 */
export interface UltimaImportacion extends RangoImportacion {
  /** Momento en que se confirmó la última importación (ISO completo). */
  importadoEl: string;
  fileName: string;
}

/**
 * Lo que enseña la pantalla de importar: el registro de la última importación o,
 * si nunca se guardó (datos anteriores a que se registrara), el rango deducido de
 * los movimientos que ya hay.
 */
export interface ResumenImportacion extends RangoImportacion {
  importadoEl?: string;
  fileName?: string;
  /** No hay registro: el rango se ha calculado a partir de los datos guardados. */
  deducida?: boolean;
}
