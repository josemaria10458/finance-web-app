import { RangoImportacion } from '../models';

const ISO_DIA = /^\d{4}-\d{2}-\d{2}/;

/** Fecha más antigua y más reciente de una lista; ignora lo que no sea una fecha ISO. */
export function rangoDeFechas(
  fechas: ReadonlyArray<string | null | undefined>
): RangoImportacion | null {
  const validas = fechas
    .filter((f): f is string => typeof f === 'string' && ISO_DIA.test(f))
    .map((f) => f.slice(0, 10))
    .sort();
  if (!validas.length) return null;
  return { desde: validas[0], hasta: validas[validas.length - 1] };
}

/**
 * Rango que cubren dos importaciones juntas. Importar un archivo antiguo después
 * de uno reciente no debe hacer retroceder hasta cuándo llegan los datos.
 */
export function fusionarRango(
  previo: RangoImportacion | null | undefined,
  nuevo: RangoImportacion | null
): RangoImportacion | null {
  if (!nuevo) return previo ? { desde: previo.desde, hasta: previo.hasta } : null;
  if (!previo) return { desde: nuevo.desde, hasta: nuevo.hasta };
  return {
    desde: previo.desde < nuevo.desde ? previo.desde : nuevo.desde,
    hasta: previo.hasta > nuevo.hasta ? previo.hasta : nuevo.hasta,
  };
}

/** Días de calendario entre dos fechas ISO (`b` − `a`), sin depender del huso horario. */
export function diasEntre(a: string, b: string): number {
  const [ya, ma, da] = a.slice(0, 10).split('-').map(Number);
  const [yb, mb, db] = b.slice(0, 10).split('-').map(Number);
  return Math.round((Date.UTC(yb, mb - 1, db) - Date.UTC(ya, ma - 1, da)) / 86_400_000);
}

export interface AvanceImportacion {
  /** Días que el archivo avanza respecto a lo ya importado (negativo si es más antiguo). */
  dias: number;
  /** Frase para enseñar junto a las fechas. */
  texto: string;
}

/** Qué aporta un archivo, por su última fecha, frente a lo que ya se había importado. */
export function describirAvance(hastaPrevio: string, hastaNuevo: string): AvanceImportacion {
  const dias = diasEntre(hastaPrevio, hastaNuevo);
  const plural = (n: number) => (n === 1 ? 'día' : 'días');
  if (dias > 0) {
    return {
      dias,
      texto: `Este archivo llega ${dias} ${plural(dias)} más allá de tu última importación.`,
    };
  }
  if (dias === 0) {
    return {
      dias,
      texto:
        'Llega hasta la misma fecha que tu última importación: solo se añadirán los registros que falten.',
    };
  }
  return {
    dias,
    texto: `Este archivo termina ${-dias} ${plural(-dias)} antes que tu última importación: no cambiará hasta cuándo llegan tus datos.`,
  };
}
