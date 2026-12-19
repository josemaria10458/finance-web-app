/**
 * Interpreta el texto Markdown que devuelve el análisis de ChatGPT.
 *
 * Se convierte en bloques para que la plantilla los pinte con elementos
 * normales: así no hace falta `innerHTML`, y nada de lo que escriba el modelo
 * puede colar HTML en la página. Solo se reconoce lo que suele usar un informe:
 * títulos, listas, tablas, negrita, cursiva, enlaces http(s) y bloques de código
 * (```), que es donde el prompt pide los datos en JSON para los gráficos.
 */

export interface SegmentoTexto {
  texto: string;
  negrita: boolean;
  cursiva: boolean;
  /** Solo enlaces http(s); cualquier otro esquema se queda como texto. */
  url: string | null;
}

export type BloqueTexto =
  | { tipo: 'titulo'; nivel: number; segmentos: SegmentoTexto[] }
  | { tipo: 'parrafo'; segmentos: SegmentoTexto[] }
  | { tipo: 'lista'; items: SegmentoTexto[][] }
  | {
      tipo: 'tabla';
      cabecera: SegmentoTexto[][];
      filas: SegmentoTexto[][][];
    }
  /** Contenido literal de un bloque ``` (sin las líneas de apertura y cierre). */
  | { tipo: 'codigo'; lenguaje: string; texto: string };

const TITULO = /^(#{1,6})\s+(.*)$/;
const VINETA = /^\s*(?:[-*•✓✔✅]|\d+[.)])\s+(.*)$/;
const VALLA = /^(`{3,}|~{3,})\s*([\w+-]*)/;
const REGLA = /^(?:-{3,}|\*{3,}|_{3,})$/;
const SEPARADOR_TABLA = /^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?$/;

/** Enlace `[texto](url)`, negrita `**x**` o cursiva `*x*`, en ese orden. */
const INLINE =
  /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|\*\*(.+?)\*\*|\*([^\s*](?:[^*]*[^\s*])?)\*/g;

function plano(texto: string): SegmentoTexto {
  return { texto, negrita: false, cursiva: false, url: null };
}

/** Separa un texto en tramos normales, en negrita, en cursiva y enlaces. */
export function segmentarInline(texto: string): SegmentoTexto[] {
  const salida: SegmentoTexto[] = [];
  let ultimo = 0;

  for (const m of texto.matchAll(INLINE)) {
    if (m.index > ultimo) salida.push(plano(texto.slice(ultimo, m.index)));

    if (m[2]) {
      salida.push({ ...plano(m[1]), url: m[2] });
    } else if (m[3] !== undefined) {
      // Dentro de la negrita puede haber un enlace o una cursiva.
      salida.push(
        ...segmentarInline(m[3]).map((s) => ({ ...s, negrita: true }))
      );
    } else {
      salida.push(
        ...segmentarInline(m[4]).map((s) => ({ ...s, cursiva: true }))
      );
    }
    ultimo = m.index + m[0].length;
  }

  if (ultimo < texto.length) salida.push(plano(texto.slice(ultimo)));
  return salida;
}

function celdas(linea: string): SegmentoTexto[][] {
  let l = linea.trim();
  if (l.startsWith('|')) l = l.slice(1);
  if (l.endsWith('|')) l = l.slice(0, -1);
  return l.split('|').map((c) => segmentarInline(c.trim()));
}

export function parsearTextoIA(texto: string): BloqueTexto[] {
  const bloques: BloqueTexto[] = [];
  const crudas = texto.replace(/\r\n?/g, '\n').split('\n');
  // Las citas (`> …`) se leen como texto normal.
  const lineas = crudas.map((l) => l.trim().replace(/^>\s?/, ''));
  let parrafo: string[] = [];

  const cerrarParrafo = () => {
    if (parrafo.length) {
      bloques.push({
        tipo: 'parrafo',
        segmentos: segmentarInline(parrafo.join(' ')),
      });
      parrafo = [];
    }
  };

  for (let i = 0; i < lineas.length; i++) {
    const linea = lineas[i];

    if (!linea || REGLA.test(linea)) {
      cerrarParrafo();
      continue;
    }

    const valla = VALLA.exec(linea);
    if (valla) {
      cerrarParrafo();
      // Se cierra con la misma marca; si el modelo no la cierra, llega al final.
      const marca = valla[1];
      const contenido: string[] = [];
      i++;
      while (i < lineas.length && !lineas[i].startsWith(marca)) {
        contenido.push(crudas[i]);
        i++;
      }
      bloques.push({
        tipo: 'codigo',
        lenguaje: valla[2].toLowerCase(),
        texto: contenido.join('\n'),
      });
      continue;
    }

    if (linea.startsWith('|')) {
      cerrarParrafo();
      const filas: string[] = [];
      while (i < lineas.length && lineas[i].startsWith('|')) {
        filas.push(lineas[i++]);
      }
      i--; // el `for` vuelve a sumar uno

      const conCabecera = filas.length > 1 && SEPARADOR_TABLA.test(filas[1]);
      bloques.push({
        tipo: 'tabla',
        cabecera: conCabecera ? celdas(filas[0]) : [],
        filas: filas.slice(conCabecera ? 2 : 0).map(celdas),
      });
      continue;
    }

    const titulo = TITULO.exec(linea);
    if (titulo) {
      cerrarParrafo();
      bloques.push({
        tipo: 'titulo',
        nivel: titulo[1].length,
        segmentos: segmentarInline(titulo[2].trim()),
      });
      continue;
    }

    const vineta = VINETA.exec(linea);
    if (vineta) {
      cerrarParrafo();
      const item = segmentarInline(vineta[1]);
      const anterior = bloques[bloques.length - 1];
      if (anterior?.tipo === 'lista') {
        anterior.items.push(item);
      } else {
        bloques.push({ tipo: 'lista', items: [item] });
      }
      continue;
    }

    parrafo.push(linea);
  }

  cerrarParrafo();
  return bloques;
}
