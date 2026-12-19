import { BloqueTexto, parsearTextoIA, segmentarInline } from './texto-ia.utils';

const plano = (texto: string) => ({ texto, negrita: false, cursiva: false, url: null });

describe('texto-ia.utils', () => {
  describe('segmentarInline', () => {
    it('separa negrita, cursiva y texto normal', () => {
      expect(segmentarInline('Un **gran** y *buen* negocio')).toEqual([
        plano('Un '),
        { ...plano('gran'), negrita: true },
        plano(' y '),
        { ...plano('buen'), cursiva: true },
        plano(' negocio'),
      ]);
    });

    it('reconoce enlaces http(s) y los combina con la negrita', () => {
      expect(segmentarInline('([SEC](https://sec.gov/10k?a=1))')).toEqual([
        plano('('),
        { ...plano('SEC'), url: 'https://sec.gov/10k?a=1' },
        plano(')'),
      ]);
      expect(segmentarInline('**[Apple](https://apple.com)**')).toEqual([
        { ...plano('Apple'), negrita: true, url: 'https://apple.com' },
      ]);
    });

    it('no convierte en enlace un esquema que no sea http(s)', () => {
      const segmentos = segmentarInline('[clic](javascript:alert(1))');
      expect(segmentos.every((s) => s.url === null)).toBeTrue();
    });

    it('no confunde un asterisco de multiplicar con cursiva', () => {
      expect(segmentarInline('5 * 3 * 2')).toEqual([plano('5 * 3 * 2')]);
    });
  });

  describe('parsearTextoIA', () => {
    it('convierte títulos, viñetas y párrafos en bloques', () => {
      const bloques = parsearTextoIA(
        [
          '## Riesgos',
          '- **Deuda**: alta',
          '- Competencia',
          '',
          'Primera línea',
          'segunda línea.',
        ].join('\n')
      );

      expect(bloques.length).toBe(3);
      expect(bloques[0]).toEqual({
        tipo: 'titulo',
        nivel: 2,
        segmentos: [plano('Riesgos')],
      });
      expect(bloques[1].tipo).toBe('lista');
      if (bloques[1].tipo === 'lista') {
        expect(bloques[1].items.length).toBe(2);
        expect(bloques[1].items[0][0]).toEqual({ ...plano('Deuda'), negrita: true });
      }
      expect(bloques[2]).toEqual({
        tipo: 'parrafo',
        segmentos: [plano('Primera línea segunda línea.')],
      });
    });

    it('interpreta una tabla con cabecera y descarta la fila separadora', () => {
      const [tabla] = parsearTextoIA(
        ['| Año | Ventas |', '|:---|---:|', '| 2023 | 383 |', '| 2024 | **391** |'].join('\n')
      );

      expect(tabla.tipo).toBe('tabla');
      if (tabla.tipo === 'tabla') {
        expect(tabla.cabecera.map((c) => c[0].texto)).toEqual(['Año', 'Ventas']);
        expect(tabla.filas.length).toBe(2);
        expect(tabla.filas[1][1][0]).toEqual({ ...plano('391'), negrita: true });
      }
    });

    it('separa la tabla del texto que la rodea', () => {
      const tipos = parsearTextoIA(
        ['Antes', '| A | B |', '|---|---|', '| 1 | 2 |', 'Después'].join('\n')
      ).map((b: BloqueTexto) => b.tipo);
      expect(tipos).toEqual(['parrafo', 'tabla', 'parrafo']);
    });

    it('acepta listas numeradas y saltos de línea de Windows', () => {
      const bloques = parsearTextoIA('1. Uno\r\n2) Dos');
      expect(bloques.length).toBe(1);
      expect(bloques[0].tipo).toBe('lista');
    });

    it('ignora las líneas horizontales y lee las citas como texto', () => {
      const bloques = parsearTextoIA('Uno\n\n---\n\n> Cita');
      expect(bloques.map((b) => b.tipo)).toEqual(['parrafo', 'parrafo']);
    });

    it('no trata una línea que empieza por negrita como viñeta', () => {
      const bloques = parsearTextoIA('**Conclusión**: razonable');
      expect(bloques.length).toBe(1);
      expect(bloques[0].tipo).toBe('parrafo');
    });

    it('extrae los bloques de código con su lenguaje y el contenido literal', () => {
      const bloques = parsearTextoIA(
        ['Antes', '```json', '{', '  "a": [1, 2]', '}', '```', 'Después'].join('\n')
      );

      expect(bloques.map((b) => b.tipo)).toEqual(['parrafo', 'codigo', 'parrafo']);
      expect(bloques[1]).toEqual({
        tipo: 'codigo',
        lenguaje: 'json',
        texto: '{\n  "a": [1, 2]\n}',
      });
    });

    it('un bloque de código sin cerrar llega hasta el final', () => {
      const bloques = parsearTextoIA('```\n| A |\n- b');
      expect(bloques).toEqual([{ tipo: 'codigo', lenguaje: '', texto: '| A |\n- b' }]);
    });

    it('lee las marcas ✓ como viñetas', () => {
      const [lista] = parsearTextoIA('✓ Punto 1: ROE 30 %\n✔ Punto 2: sin deuda');
      expect(lista.tipo).toBe('lista');
      if (lista.tipo === 'lista') {
        expect(lista.items.map((i) => i[0].texto)).toEqual([
          'Punto 1: ROE 30 %',
          'Punto 2: sin deuda',
        ]);
      }
    });

    it('deja el HTML como texto, sin interpretarlo', () => {
      const [bloque] = parsearTextoIA('<img src=x onerror=alert(1)>');
      expect(bloque.tipo).toBe('parrafo');
      if (bloque.tipo === 'parrafo') {
        expect(bloque.segmentos[0].texto).toBe('<img src=x onerror=alert(1)>');
      }
    });
  });
});
