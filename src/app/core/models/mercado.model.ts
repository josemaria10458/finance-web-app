/** Modelos de la API de mercado (`api/` en este repo). */

export interface ResultadoBusqueda {
  simbolo: string;
  nombre: string;
  tipo: string | null;
  tipoTexto: string | null;
  mercado: string | null;
  moneda: string | null;
}

export interface Cotizacion {
  /** Identificador con el que se pidió (ISIN o símbolo). */
  id: string;
  isin: string | null;
  simbolo: string | null;
  nombre?: string | null;
  /** Precio en la divisa en la que cotiza el activo. */
  precio: number | null;
  /** Precio convertido a `divisaBase`. */
  precioBase: number | null;
  moneda: string | null;
  divisaBase: string;
  cierreAnterior?: number | null;
  variacionDiaPct: number | null;
  mercado?: string | null;
  tipo?: string | null;
  /** Epoch en segundos. */
  actualizado?: number | null;
  /** Quién dio el precio: Yahoo Finance o, si no tenía datos, una fuente de respaldo. */
  fuente?: string | null;
  /** Lo que falló antes de dar con una fuente que respondiera. */
  avisos?: string[];
  error?: string;
}

export interface PesoNombrado {
  nombre: string;
  pesoPct: number;
}

export interface PosicionFondo {
  simbolo: string;
  nombre: string;
  pesoPct: number;
}

export interface DatosYahoo {
  nombre: string | null;
  tipo: string | null;
  moneda: string | null;
  mercado: string | null;
  gestora: string | null;
  categoria: string | null;
  terPct: number | null;
  patrimonio: number | null;
  rentabilidadYtdPct: number | null;
  rentabilidad3aPct: number | null;
  rentabilidad5aPct: number | null;
  dividendoPct: number | null;
  beta: number | null;
  per: number | null;
  nav: number | null;
  sectores: PesoNombrado[] | null;
  principalesPosiciones: PosicionFondo[] | null;
  tiposActivo: PesoNombrado[] | null;
}

export interface DatosMorningstar {
  nombre?: string;
  isin?: string;
  codigoMorningstar?: string;
  ticker?: string;
  mercado?: string;
  moneda?: string;
  tipoInversion?: string;
  terPct?: number;
  categoria?: string;
  indiceReferencia?: string;
}

/**
 * Morningstar tarda ~16 s en responder: `pendiente` quiere decir que la consulta
 * sigue en el servidor y estará lista al volver a pedir la ficha.
 */
export type EstadoMorningstar = 'ok' | 'pendiente' | 'sin datos' | 'no aplica';

/** De dónde sale cada parte de la ficha. */
export interface FuentesFicha {
  cotizacion: string | null;
  ficha: string | null;
  morningstar: EstadoMorningstar;
}

export interface FichaInstrumento {
  simbolo: string;
  isin: string | null;
  cotizacion: Cotizacion;
  yahoo: DatosYahoo;
  morningstar: DatosMorningstar;
  fuentes?: FuentesFicha;
  /** Explicaciones para el usuario cuando falta algo o viene de un respaldo. */
  avisos?: string[];
}

export interface FuenteAnalisis {
  titulo: string;
  url: string;
}

/** Análisis de una acción redactado por ChatGPT en el servidor. */
export interface AnalisisIA {
  simbolo: string;
  nombre: string;
  /** Modelo de OpenAI que lo generó. */
  modelo: string;
  /** Markdown: títulos, listas, tablas, **negrita**, *cursiva* y enlaces. */
  texto: string;
  /** Páginas que consultó el modelo al investigar (solo http/https). */
  fuentes: FuenteAnalisis[];
  /** Fecha ISO de cuando se generó; un análisis reciente se reutiliza unas horas. */
  generadoEn: string;
}

export interface PuntoHistorico {
  /** Epoch en segundos. */
  t: number;
  c: number;
}

export interface HistoricoPrecios {
  simbolo: string;
  moneda: string | null;
  rango: string;
  puntos: PuntoHistorico[];
  /** Quién dio la serie (Yahoo Finance o una fuente de respaldo). */
  fuente?: string;
  /** Limitación de la fuente de respaldo (p. ej. «solo ofrece el último año»). */
  aviso?: string;
}

export const RANGOS_HISTORICO = [
  { valor: '1mo', etiqueta: '1M' },
  { valor: '3mo', etiqueta: '3M' },
  { valor: '6mo', etiqueta: '6M' },
  { valor: 'ytd', etiqueta: 'Año' },
  { valor: '1y', etiqueta: '1A' },
  { valor: '5y', etiqueta: '5A' },
  { valor: 'max', etiqueta: 'Máx' },
] as const;

export type RangoHistorico = (typeof RANGOS_HISTORICO)[number]['valor'];

// --------------------------------------------------------------------------- //
// Trade Republic
// --------------------------------------------------------------------------- //

/**
 * Cómo pide Trade Republic el segundo factor: `app` se aprueba desde el móvil
 * y no tiene código; `autenticador` espera un TOTP.
 */
export type TrMetodo = 'app' | 'autenticador';

export type TrEstado = 'esperando' | 'codigo' | 'confirmada' | 'error';

export interface TrLoginResultado {
  sessionId: string;
  metodo: TrMetodo;
  segundosParaConfirmar: number;
  mensaje: string;
}

export interface TrEstadoSesion {
  estado: TrEstado;
  metodo: TrMetodo;
  mensaje: string | null;
}

export interface TrPosicion {
  isin: string | null;
  nombre: string;
  acciones: number | null;
  precioMedio: number | null;
  costeTotal: number | null;
  precioActual: number | null;
  simbolo: string | null;
  variacionDiaPct: number | null;
  valorMercado: number | null;
  plusvalia: number | null;
}

export interface TrEfectivo {
  moneda: string;
  importe: number | null;
}

/** Una compra, con lo mínimo que necesita la API para reconstruir la cartera. */
export interface LoteCartera {
  id: string;
  fecha: string;
  acciones: number;
}

/** Serie en base 100 con sus rentabilidades, para comparar cartera e índices. */
export interface SerieComparada {
  clave: string;
  nombre: string;
  /** Valores del tramo dibujado, rebasados a 100 en su primer punto. */
  valores: (number | null)[];
  /** Variación del tramo dibujado. */
  totalPct: number | null;
  /** Anualizada del tramo dibujado. */
  anualPct: number | null;
  /** Lo que llevas en el año en curso, desde el 1 de enero. */
  ytdPct: number | null;
  /** Desde la primera compra, sea cual sea el rango que se esté viendo. */
  maxPct: number | null;
  /** Anualizada desde la primera compra. */
  maxAnualPct: number | null;
}

export interface HistoricoComparado {
  divisaBase: string;
  rango: string;
  fechas: string[];
  series: SerieComparada[];
}

export interface TrCartera {
  posiciones: TrPosicion[];
  efectivo: TrEfectivo[];
  divisaBase: string;
  /** Divisa de la cuenta de Trade Republic, en la que da el coste. */
  divisaCuenta: string;
  /** Cambio aplicado al coste para llevarlo a `divisaBase`. */
  cambioAplicado: number;
}
