/**
 * Convierte los bloques JSON del análisis de ChatGPT en datos para gráficos.
 *
 * El prompt (`api/prompts/analisis.md`) pide un JSON por sección con un eje
 * (`periodos`, `empresas`, `metodos`…) y una lista de valores por métrica. El
 * modelo no siempre respeta los nombres de las claves, así que aquí no se busca
 * cada sección por su nombre: se reconoce la forma de los datos.
 *
 * - Un objeto con un eje y listas numéricas del mismo largo es una sección de
 *   gráficos. Las series se agrupan por unidad (%, millones, veces, precio) y
 *   cada unidad va en su gráfico: nunca se mezclan dos escalas en un eje.
 * - Si el eje son años se dibuja la evolución; si son empresas o métodos, un
 *   gráfico pequeño de barras por métrica, para comparar categorías.
 * - Un objeto de listas del largo del eje (la sensibilidad del DCF) es una
 *   matriz y se pinta como tabla sombreada.
 * - Una lista de objetos (riesgos, catalizadores) es una tabla.
 */

import { BloqueTexto, parsearTextoIA } from './texto-ia.utils';

export type UnidadSerie = 'pct' | 'millones' | 'veces' | 'precio' | 'otro';

export interface SerieIA {
  etiqueta: string;
  unidad: UnidadSerie;
  valores: (number | null)[];
}

export interface GraficoIA {
  /** `barras-h`: una barra horizontal por categoría (empresa, método…). */
  tipo: 'linea' | 'barras' | 'barras-h';
  titulo: string;
  unidad: UnidadSerie;
  divisa: string | null;
  etiquetas: string[];
  /** Qué puntos son estimaciones (`2025E`): se dibujan atenuados. */
  estimados: boolean[];
  series: SerieIA[];
  /** Resalta la primera categoría: la empresa frente a sus competidores. */
  destacarPrimera: boolean;
}

export interface TablaIA {
  titulo: string | null;
  columnas: string[];
  filas: string[][];
  /** La primera celda de cada fila es su nombre (se pinta como cabecera). */
  conNombreFila: boolean;
  /** Intensidad 0-1 de cada celda, para sombrear una matriz de valores. */
  intensidades: (number | null)[][] | null;
}

export interface SeccionIA {
  titulo: string;
  graficos: GraficoIA[];
  /** Los mismos datos de los gráficos en tabla, para quien no los pueda ver. */
  datos: TablaIA | null;
  tablas: TablaIA[];
  notas: string[];
}

export type BloqueAnalisis =
  | Exclude<BloqueTexto, { tipo: 'codigo' }>
  | { tipo: 'codigo'; texto: string }
  | { tipo: 'graficos'; secciones: SeccionIA[] };

/** Series como máximo en un mismo gráfico (las que tiene la paleta). */
export const MAX_SERIES_GRAFICO = 4;

/**
 * Cuántas veces puede ser mayor una serie que otra para compartir gráfico. Con
 * más diferencia la pequeña queda aplastada contra el eje y no se lee.
 */
const MAX_ESCALA = 10;

/** Mayor valor absoluto de una serie (0 si no tiene datos). */
function magnitud(valores: (number | null)[]): number {
  return valores.reduce<number>((m, v) => (v == null ? m : Math.max(m, Math.abs(v))), 0);
}

// --------------------------------------------------------------------------- //
// Texto del análisis
// --------------------------------------------------------------------------- //

/**
 * Bloques del análisis listos para pintar: los JSON pasan a gráficos y el resto
 * de bloques de código (plantillas del prompt con tablas o viñetas) se leen como
 * Markdown normal.
 */
export function bloquesAnalisis(texto: string): BloqueAnalisis[] {
  return parsearTextoIA(texto).flatMap((b): BloqueAnalisis[] => {
    if (b.tipo !== 'codigo') return [b];

    const pareceJson = b.lenguaje.startsWith('json') || /^\s*[[{]/.test(b.texto);
    if (pareceJson) {
      const valor = interpretarJson(b.texto);
      const secciones = valor === undefined ? [] : extraerSecciones(valor);
      if (secciones.length) return [{ tipo: 'graficos', secciones }];
      return b.texto.trim() ? [{ tipo: 'codigo', texto: b.texto }] : [];
    }

    if (!b.lenguaje || ['markdown', 'md', 'text', 'txt', 'plaintext'].includes(b.lenguaje)) {
      return parsearTextoIA(b.texto).map((interior): BloqueAnalisis =>
        interior.tipo === 'codigo' ? { tipo: 'codigo', texto: interior.texto } : interior
      );
    }
    return [{ tipo: 'codigo', texto: b.texto }];
  });
}

/** `JSON.parse` que perdona comas finales y comentarios `//` de línea entera. */
export function interpretarJson(texto: string): unknown {
  const limpio = texto
    .split('\n')
    .filter((l) => !/^\s*\/\//.test(l))
    .join('\n')
    .replace(/,\s*([}\]])/g, '$1');
  try {
    return JSON.parse(limpio);
  } catch {
    return undefined;
  }
}

// --------------------------------------------------------------------------- //
// Claves, unidades y números
// --------------------------------------------------------------------------- //

/** Claves que suelen hacer de eje, en orden de preferencia. */
const CLAVES_EJE = [
  'periodos',
  'periodo',
  'anios',
  'anos',
  'ejercicios',
  'fechas',
  'trimestres',
  'empresas',
  'companias',
  'competidores',
  'comparables',
  'metodos',
  'tasas_descuento',
  'tasas',
  'escenarios',
  'categorias',
  'etiquetas',
];
const CLAVE_TEMPORAL = /^(periodos?|anios|anos|ejercicios|fechas|trimestres)$/;
const CLAVE_ENTIDAD = /empresa|compania|competidor|comparable/;
const ETIQUETA_TEMPORAL = /^(?:FY\s*)?(?:19|20)\d{2}|^[QT][1-4]\b|^H[12]\b/i;
const ESTIMADO = /\d\s*[Ee]\b|\best\b|\(e\)|estim/i;

const DIVISAS = new Set([
  'usd', 'eur', 'gbp', 'chf', 'jpy', 'cad', 'aud', 'dkk', 'sek', 'nok', 'cny', 'hkd',
]);
const TOKENS_MILLONES = new Set(['millones', 'millon', 'mill', 'mm', 'mn', 'millions', 'm']);
const TOKENS_VECES = new Set(['x', 'ratio', 'veces', 'pe', 'per', 'peg', 'multiplo', 'ev']);
const TOKENS_PCT = new Set([
  'roe', 'roic', 'roa', 'margen', 'crecimiento', 'upside', 'downside', 'rentabilidad',
  'retorno', 'yield', 'payout', 'tasa', 'tir', 'cagr',
]);
const TOKENS_PRECIO = new Set(['precio', 'accion', 'eps', 'bpa', 'dpa', 'target', 'objetivo']);

const TITULOS: Record<string, string> = {
  rentabilidad_historica: 'Rentabilidad histórica',
  proyecciones: 'Proyecciones',
  crecimiento: 'Ingresos y EBITDA',
  margenes: 'Márgenes',
  deuda: 'Deuda y liquidez',
  comparables: 'Comparativa con competidores',
  valorizacion: 'Valoración',
  valoracion: 'Valoración',
  sensibilidad_dcf: 'Sensibilidad del DCF',
  riesgos: 'Riesgos',
  catalizadores: 'Catalizadores',
  resumen_ejecutivo: 'Resumen ejecutivo',
};

const SIGLAS: Record<string, string> = {
  pe: 'PER', per: 'PER', peg: 'PEG', roe: 'ROE', roic: 'ROIC', roa: 'ROA', eps: 'EPS',
  bpa: 'BPA', ebitda: 'EBITDA', ebit: 'EBIT', dcf: 'DCF', ev: 'EV', fcf: 'FCF',
  wacc: 'WACC', capex: 'CAPEX', tir: 'TIR', cagr: 'CAGR', usd: 'USD', eur: 'EUR',
};

const TILDES: Record<string, string> = {
  historica: 'histórica', historico: 'histórico', margenes: 'márgenes',
  metodos: 'métodos', metodo: 'método', valorizacion: 'valoración',
  valoracion: 'valoración', accion: 'acción', interes: 'interés', anios: 'años',
  compania: 'compañía', companias: 'compañías', analisis: 'análisis',
  proyeccion: 'proyección', mitigation: 'mitigación', mitigacion: 'mitigación',
  calificacion: 'calificación', recomendacion: 'recomendación', multiplo: 'múltiplo',
  multiplos: 'múltiplos',
};

function normalizar(clave: string): string {
  return clave
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

function tokens(clave: string): string[] {
  return normalizar(clave)
    .replace(/%/g, ' % ')
    .split(/[\s_\-/]+/)
    .filter(Boolean);
}

/** Unidad de una serie a partir de su clave (`margen_bruto_%`, `deuda_millones`…). */
export function unidadDeClave(clave: string): UnidadSerie {
  const t = tokens(clave);
  const tiene = (conjunto: Set<string>) => t.some((x) => conjunto.has(x));
  if (t.includes('%') || t.includes('pct') || t.includes('porcentaje')) return 'pct';
  if (tiene(TOKENS_MILLONES)) return 'millones';
  if (tiene(TOKENS_VECES)) return 'veces';
  if (tiene(TOKENS_PCT)) return 'pct';
  if (tiene(TOKENS_PRECIO)) return 'precio';
  return 'otro';
}

export function divisaDeClave(clave: string): string | null {
  const divisa = tokens(clave).find((x) => DIVISAS.has(x));
  return divisa ? divisa.toUpperCase() : null;
}

/** Nombre legible de una clave: `crecimiento_eps_e` → «Crecimiento EPS (est.)». */
export function etiquetar(clave: string, quitarUnidad = false): string {
  let t = tokens(clave);
  let estimado = false;
  if (t.length > 1 && t[t.length - 1] === 'e') {
    t = t.slice(0, -1);
    estimado = true;
  }
  if (quitarUnidad) {
    const sinUnidad = t.filter(
      (x) => x !== '%' && x !== 'pct' && !DIVISAS.has(x) && !TOKENS_MILLONES.has(x)
    );
    if (sinUnidad.length) t = sinUnidad;
  }
  const texto = t
    .map((x) => SIGLAS[x] ?? TILDES[x] ?? x)
    .join(' ')
    .replace('upside downside', 'upside/downside');
  const capital = texto.charAt(0).toUpperCase() + texto.slice(1);
  return estimado ? `${capital} (est.)` : capital;
}

function tituloSeccion(clave: string): string {
  return TITULOS[normalizar(clave).replace(/\s+/g, '_')] ?? etiquetar(clave);
}

/**
 * Número de un valor del JSON. Acepta cadenas como `"12,5 %"`, `"-3.2"` o
 * `"1.234,5"`; devuelve `null` si no empieza por un número (`"n/d"`, `"Q1 2025"`).
 */
export function aNumero(valor: unknown): number | null {
  if (typeof valor === 'number') return Number.isFinite(valor) ? valor : null;
  if (typeof valor !== 'string') return null;
  const m = /^[\s$€£~≈]*([+-]?\d[\d.,]*)/.exec(valor.replace(/\u2212/g, '-'));
  if (!m) return null;

  let s = m[1].replace(/[.,]$/, '');
  const punto = s.lastIndexOf('.');
  const coma = s.lastIndexOf(',');
  if (punto >= 0 && coma >= 0) {
    // El último separador es el decimal.
    s = coma > punto ? s.replace(/\./g, '').replace(',', '.') : s.replace(/,/g, '');
  } else if (coma >= 0) {
    s = /^[+-]?\d{1,3}(,\d{3}){2,}$/.test(s) ? s.replace(/,/g, '') : s.replace(',', '.');
  } else if ((s.match(/\./g) ?? []).length > 1) {
    s = s.replace(/\./g, '');
  }
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

/** Valores de una lista si es numérica: admite huecos (`null`, `"n/d"`). */
function valoresNumericos(lista: unknown[]): (number | null)[] | null {
  const valores = lista.map(aNumero);
  if (!valores.some((v) => v != null)) return null;
  const huecosValidos = lista.every(
    (v, i) =>
      valores[i] != null ||
      v == null ||
      (typeof v === 'string' && v.trim().length <= 6)
  );
  return huecosValidos ? valores : null;
}

function esObjeto(valor: unknown): valor is Record<string, unknown> {
  return typeof valor === 'object' && valor !== null && !Array.isArray(valor);
}

function esEscalar(valor: unknown): valor is string | number | boolean {
  return typeof valor === 'string' || typeof valor === 'number' || typeof valor === 'boolean';
}

function texto(valor: unknown): string {
  if (valor == null) return '—';
  if (esEscalar(valor)) return String(valor);
  return JSON.stringify(valor);
}

// --------------------------------------------------------------------------- //
// Formato
// --------------------------------------------------------------------------- //

function numero(valor: number, decimales: number): string {
  return valor.toLocaleString('es-ES', {
    minimumFractionDigits: 0,
    maximumFractionDigits: decimales,
  });
}

export function textoUnidad(unidad: UnidadSerie, divisa: string | null): string {
  switch (unidad) {
    case 'pct':
      return '%';
    case 'millones':
      return divisa ? `millones ${divisa}` : 'millones';
    case 'veces':
      return 'veces';
    case 'precio':
      return divisa ?? '';
    default:
      return '';
  }
}

/** «A», «A y B», «A, B y C». */
function enumerar(nombres: string[]): string {
  if (nombres.length <= 1) return nombres[0] ?? '';
  const [ultimo, ...resto] = [...nombres].reverse();
  const primeros = resto.reverse().join(', ');
  return `${primeros} y ${ultimo.charAt(0).toLowerCase()}${ultimo.slice(1)}`;
}

export function formatearValor(
  valor: number | null | undefined,
  unidad: UnidadSerie,
  divisa: string | null = null
): string {
  if (valor == null) return '—';
  const sufijoDivisa = divisa ? ` ${divisa}` : '';
  switch (unidad) {
    case 'pct':
      return `${numero(valor, 1)} %`;
    case 'millones':
      return `${numero(valor, Math.abs(valor) < 100 ? 1 : 0)} M${sufijoDivisa}`;
    case 'veces':
      return `${numero(valor, 2)}x`;
    case 'precio':
      return `${numero(valor, 2)}${sufijoDivisa}`;
    default:
      return numero(valor, 2);
  }
}

// --------------------------------------------------------------------------- //
// Extracción
// --------------------------------------------------------------------------- //

/** Secciones de gráficos y tablas que contiene un JSON del análisis. */
export function extraerSecciones(valor: unknown, titulo = ''): SeccionIA[] {
  if (Array.isArray(valor)) {
    const tabla = tablaDeObjetos(valor, null);
    return tabla ? [seccionVacia(titulo || 'Datos', { tablas: [tabla] })] : [];
  }
  if (!esObjeto(valor)) return [];

  const eje = buscarEje(valor);
  if (eje) return seccionConEje(valor, eje, titulo);

  // Un contenedor: cada clave es una sección y los escalares, notas o métricas.
  const salida: SeccionIA[] = [];
  const escalares: [string, string | number | boolean][] = [];
  for (const [clave, v] of Object.entries(valor)) {
    if (esEscalar(v)) {
      escalares.push([clave, v]);
    } else if (Array.isArray(v)) {
      const tabla = tablaDeObjetos(v, null);
      if (tabla) salida.push(seccionVacia(tituloSeccion(clave), { tablas: [tabla] }));
    } else {
      salida.push(...extraerSecciones(v, tituloSeccion(clave)));
    }
  }

  if (escalares.length) {
    const metricas: TablaIA = {
      titulo: null,
      columnas: ['Dato', 'Valor'],
      filas: escalares.map(([k, v]) => [etiquetar(k), String(v)]),
      conNombreFila: true,
      intensidades: null,
    };
    // Sin más contenido es una ficha de datos sueltos (resumen, recomendación).
    if (!salida.length) return [seccionVacia(titulo || 'Datos', { tablas: [metricas] })];
    salida.unshift(
      seccionVacia(titulo, {
        notas: escalares.map(([k, v]) => `${etiquetar(k)}: ${String(v)}`),
      })
    );
  }
  return salida;
}

function seccionVacia(titulo: string, parcial: Partial<SeccionIA>): SeccionIA {
  return { titulo, graficos: [], datos: null, tablas: [], notas: [], ...parcial };
}

interface Eje {
  clave: string;
  etiquetas: string[];
  temporal: boolean;
}

function buscarEje(objeto: Record<string, unknown>): Eje | null {
  const entradas = Object.entries(objeto);
  const esEtiquetas = (v: unknown): v is (string | number)[] =>
    Array.isArray(v) &&
    v.length > 0 &&
    v.every((x) => typeof x === 'string' || typeof x === 'number');

  let encontrada: [string, (string | number)[]] | undefined;
  for (const nombre of CLAVES_EJE) {
    const e = entradas.find(
      ([k, v]) => normalizar(k).replace(/\s+/g, '_') === nombre && esEtiquetas(v)
    );
    if (e) {
      encontrada = e as [string, (string | number)[]];
      break;
    }
  }
  // Si no tiene un nombre conocido, la primera lista de textos que no sean números.
  encontrada ??= entradas.find(
    ([, v]) => esEtiquetas(v) && v.every((x) => typeof x === 'string' && aNumero(x) == null)
  ) as [string, string[]] | undefined;
  if (!encontrada) return null;

  const [clave, lista] = encontrada;
  const etiquetas = lista.map((x) => String(x).trim());
  const temporal =
    CLAVE_TEMPORAL.test(normalizar(clave)) ||
    etiquetas.every((e) => ETIQUETA_TEMPORAL.test(e));
  return { clave, etiquetas, temporal };
}

function seccionConEje(
  objeto: Record<string, unknown>,
  eje: Eje,
  titulo: string
): SeccionIA[] {
  const n = eje.etiquetas.length;
  const series: (SerieIA & { divisa: string | null })[] = [];
  const textos: [string, unknown[]][] = [];
  const tablas: TablaIA[] = [];
  const notas: string[] = [];
  const otras: SeccionIA[] = [];
  let divisaSeccion: string | null = null;

  for (const [clave, v] of Object.entries(objeto)) {
    if (clave === eje.clave) continue;

    if (esEscalar(v)) {
      const k = normalizar(clave);
      if (['moneda', 'divisa', 'currency'].includes(k) && typeof v === 'string') {
        divisaSeccion = v.trim().toUpperCase();
      }
      notas.push(`${etiquetar(clave)}: ${String(v)}`);
    } else if (Array.isArray(v)) {
      const valores = v.length === n ? valoresNumericos(v) : null;
      const tabla = valores ? null : tablaDeObjetos(v, etiquetar(clave));
      if (valores) {
        series.push({
          etiqueta: etiquetar(clave, true),
          unidad: unidadDeClave(clave),
          divisa: divisaDeClave(clave),
          valores,
        });
      } else if (tabla) {
        tablas.push(tabla);
      } else if (v.length === n) {
        textos.push([clave, v]);
      }
    } else if (esObjeto(v)) {
      const matriz = matrizDe(v, eje, etiquetar(clave));
      if (matriz) tablas.push(matriz);
      else otras.push(...extraerSecciones(v, tituloSeccion(clave)));
    }
  }

  // Sin nombre de sección (el JSON es directamente la tabla), se titula con las series.
  const tituloFinal = titulo || enumerar(series.map((s) => s.etiqueta)) || 'Datos';
  const graficos = n >= 2 ? construirGraficos(series, eje, tituloFinal, divisaSeccion) : [];

  const datos: TablaIA | null =
    series.length || textos.length
      ? {
          titulo: null,
          columnas: [etiquetar(eje.clave), ...eje.etiquetas],
          filas: [
            ...series.map((s) => {
              const divisa = s.divisa ?? divisaSeccion;
              const unidad = textoUnidad(s.unidad, divisa);
              return [
                unidad ? `${s.etiqueta} (${unidad})` : s.etiqueta,
                ...s.valores.map((x) => formatearValor(x, s.unidad, null)),
              ];
            }),
            ...textos.map(([clave, lista]) => [etiquetar(clave), ...lista.map(texto)]),
          ],
          conNombreFila: true,
          intensidades: null,
        }
      : null;

  if (!graficos.length && !datos && !tablas.length && !notas.length) return otras;
  return [{ titulo: tituloFinal, graficos, datos, tablas, notas }, ...otras];
}

function construirGraficos(
  series: (SerieIA & { divisa: string | null })[],
  eje: Eje,
  titulo: string,
  divisaSeccion: string | null
): GraficoIA[] {
  const estimados = eje.etiquetas.map((e) => ESTIMADO.test(e));
  const base = { etiquetas: eje.etiquetas, estimados };

  // Categorías (empresas, métodos): un gráfico pequeño por métrica, porque cada
  // una tiene su escala (un PER de 25 junto a un PEG de 1,5 no se leería).
  if (!eje.temporal) {
    const destacarPrimera = CLAVE_ENTIDAD.test(normalizar(eje.clave));
    return series.map((s) => {
      const divisa = s.divisa ?? divisaSeccion;
      const unidad = textoUnidad(s.unidad, divisa);
      return {
        ...base,
        tipo: 'barras-h',
        titulo: unidad ? `${s.etiqueta} (${unidad})` : s.etiqueta,
        unidad: s.unidad,
        divisa,
        series: [{ etiqueta: s.etiqueta, unidad: s.unidad, valores: s.valores }],
        destacarPrimera,
      };
    });
  }

  // Evolución: un gráfico por unidad y orden de magnitud, en el orden en que
  // aparecen. Una cobertura de intereses de 40x junto a un ratio de 1x dejaría
  // este pegado al eje, así que van en gráficos distintos.
  const grupos: { unidad: UnidadSerie; min: number; max: number; series: typeof series }[] = [];
  for (const s of series) {
    const m = magnitud(s.valores);
    const grupo = grupos.find(
      (g) =>
        g.unidad === s.unidad &&
        g.series.length < MAX_SERIES_GRAFICO &&
        (m === 0 || g.max === 0 || Math.max(g.max, m) / Math.min(g.min, m) <= MAX_ESCALA)
    );
    if (grupo) {
      grupo.series.push(s);
      if (m > 0) {
        grupo.min = grupo.min ? Math.min(grupo.min, m) : m;
        grupo.max = Math.max(grupo.max, m);
      }
    } else {
      grupos.push({ unidad: s.unidad, min: m, max: m, series: [s] });
    }
  }
  const trozos = grupos.map((g) => g.series);

  return trozos.map((trozo) => {
    const unidad = trozo[0].unidad;
    const divisa = trozo.find((s) => s.divisa)?.divisa ?? divisaSeccion;
    const textoU = textoUnidad(unidad, divisa);
    const nombre = trozos.length === 1 || trozo.length > 1 ? titulo : trozo[0].etiqueta;
    return {
      ...base,
      tipo: unidad === 'millones' ? 'barras' : 'linea',
      titulo: textoU ? `${nombre} (${textoU})` : nombre,
      unidad,
      divisa,
      series: trozo.map(({ etiqueta, unidad: u, valores }) => ({ etiqueta, unidad: u, valores })),
      destacarPrimera: false,
    };
  });
}

/** `{ "crecimiento_2.5%": [..], "crecimiento_3.5%": [..] }` sobre el eje: una matriz. */
function matrizDe(
  objeto: Record<string, unknown>,
  eje: Eje,
  titulo: string
): TablaIA | null {
  const filas = Object.entries(objeto);
  if (!filas.length) return null;
  const valores = filas.map(([, v]) =>
    Array.isArray(v) && v.length === eje.etiquetas.length ? valoresNumericos(v) : null
  );
  if (valores.some((v) => v == null)) return null;

  const todos = (valores as (number | null)[][]).flat().filter((v): v is number => v != null);
  const min = Math.min(...todos);
  const max = Math.max(...todos);
  const recorrido = max - min;
  return {
    titulo,
    columnas: [etiquetar(eje.clave), ...eje.etiquetas],
    filas: filas.map(([clave], i) => [
      etiquetar(clave),
      ...(valores[i] as (number | null)[]).map((v) => formatearValor(v, 'otro')),
    ]),
    conNombreFila: true,
    intensidades: (valores as (number | null)[][]).map((fila) =>
      fila.map((v) => (v == null ? null : recorrido ? (v - min) / recorrido : 0.5))
    ),
  };
}

/** Una lista de objetos (riesgos, catalizadores…) como tabla. */
function tablaDeObjetos(lista: unknown[], titulo: string | null): TablaIA | null {
  const objetos = lista.filter(esObjeto);
  if (!objetos.length || objetos.length !== lista.length) return null;

  const claves: string[] = [];
  for (const o of objetos) {
    for (const k of Object.keys(o)) if (!claves.includes(k)) claves.push(k);
  }
  return {
    titulo,
    columnas: claves.map((k) => etiquetar(k)),
    filas: objetos.map((o) => claves.map((k) => texto(o[k]))),
    conNombreFila: false,
    intensidades: null,
  };
}
