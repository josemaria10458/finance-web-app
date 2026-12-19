import {
  aNumero,
  bloquesAnalisis,
  etiquetar,
  extraerSecciones,
  formatearValor,
  interpretarJson,
  unidadDeClave,
} from './graficos-ia.utils';

describe('graficos-ia.utils', () => {
  describe('unidadDeClave', () => {
    it('reconoce la unidad por el nombre de la clave', () => {
      expect(unidadDeClave('margen_bruto_%')).toBe('pct');
      expect(unidadDeClave('roe')).toBe('pct');
      expect(unidadDeClave('crecimiento_eps_e')).toBe('pct');
      expect(unidadDeClave('ingresos_millones_usd')).toBe('millones');
      expect(unidadDeClave('ebitda_x_deuda')).toBe('veces');
      expect(unidadDeClave('pe_actual')).toBe('veces');
      expect(unidadDeClave('ratio_corriente')).toBe('veces');
      expect(unidadDeClave('valor_por_accion')).toBe('precio');
      expect(unidadDeClave('empleados')).toBe('otro');
    });

    it('no confunde trozos de palabras con siglas', () => {
      // «operativo» contiene «pe» y no es un PER.
      expect(unidadDeClave('margen_operativo')).toBe('pct');
    });
  });

  describe('etiquetar', () => {
    it('pone siglas, tildes y marca las estimaciones', () => {
      expect(etiquetar('crecimiento_eps_e')).toBe('Crecimiento EPS (est.)');
      expect(etiquetar('rentabilidad_historica')).toBe('Rentabilidad histórica');
      expect(etiquetar('pe_actual')).toBe('PER actual');
    });

    it('puede quitar la unidad del nombre', () => {
      expect(etiquetar('ingresos_millones_usd', true)).toBe('Ingresos');
      expect(etiquetar('margen_bruto_%', true)).toBe('Margen bruto');
    });
  });

  describe('aNumero', () => {
    it('lee números y cadenas con formato español o inglés', () => {
      expect(aNumero(12.5)).toBe(12.5);
      expect(aNumero('12,5 %')).toBe(12.5);
      expect(aNumero('-3.2')).toBe(-3.2);
      expect(aNumero('1.234,5')).toBe(1234.5);
      expect(aNumero('1,234.5')).toBe(1234.5);
      expect(aNumero('$ 210')).toBe(210);
    });

    it('devuelve null si no empieza por un número', () => {
      expect(aNumero('n/d')).toBeNull();
      expect(aNumero('Q1 2025')).toBeNull();
      expect(aNumero(null)).toBeNull();
      expect(aNumero(Number.NaN)).toBeNull();
    });
  });

  describe('interpretarJson', () => {
    it('perdona comas finales y comentarios de línea', () => {
      expect(interpretarJson('{\n  // nota\n  "a": [1, 2,],\n}')).toEqual({ a: [1, 2] });
    });

    it('devuelve undefined si no es JSON', () => {
      expect(interpretarJson('{ "roe": [valores] }')).toBeUndefined();
    });
  });

  describe('formatearValor', () => {
    it('formatea según la unidad', () => {
      expect(formatearValor(12.345, 'pct')).toBe('12,3 %');
      expect(formatearValor(391035, 'millones', 'USD')).toBe('391.035 M USD');
      expect(formatearValor(1.5, 'veces')).toBe('1,5x');
      expect(formatearValor(null, 'pct')).toBe('—');
    });
  });

  describe('extraerSecciones', () => {
    it('dibuja la evolución de las métricas de un mismo tipo en un gráfico de líneas', () => {
      const [historica, proyecciones] = extraerSecciones({
        rentabilidad_historica: {
          periodos: ['2022', '2023', '2024'],
          roe: [150, 156, 160],
          roic: [55, 58, 60],
          margen_operativo: [30, 29.8, 31.5],
        },
        proyecciones: {
          periodos: ['2025E', '2026E'],
          roe_e: [158, 155],
          crecimiento_eps_e: [9.5, 8],
        },
      });

      expect(historica.titulo).toBe('Rentabilidad histórica');
      expect(historica.graficos.length).toBe(1);
      const [g] = historica.graficos;
      expect(g.tipo).toBe('linea');
      expect(g.unidad).toBe('pct');
      expect(g.titulo).toBe('Rentabilidad histórica (%)');
      expect(g.etiquetas).toEqual(['2022', '2023', '2024']);
      expect(g.series.map((s) => s.etiqueta)).toEqual(['ROE', 'ROIC', 'Margen operativo']);
      expect(g.estimados).toEqual([false, false, false]);

      expect(proyecciones.graficos[0].estimados).toEqual([true, true]);
      expect(proyecciones.graficos[0].series[0].etiqueta).toBe('ROE (est.)');
    });

    it('separa en gráficos distintos las series de distinta unidad', () => {
      const [seccion] = extraerSecciones({
        crecimiento: {
          periodos: ['2023', '2024', '2025E'],
          ingresos_millones_usd: [383285, 391035, 410000],
          ebitda_millones_usd: [125820, 134661, 140000],
          'crecimiento_anual_%': [-2.8, 2, 4.9],
        },
      });

      expect(seccion.titulo).toBe('Ingresos y EBITDA');
      expect(seccion.graficos.map((g) => [g.tipo, g.titulo])).toEqual([
        ['barras', 'Ingresos y EBITDA (millones USD)'],
        ['linea', 'Crecimiento anual (%)'],
      ]);
      expect(seccion.graficos[0].estimados).toEqual([false, false, true]);
      expect(seccion.datos?.columnas).toEqual(['Periodos', '2023', '2024', '2025E']);
      expect(seccion.datos?.filas[0]).toEqual([
        'Ingresos (millones USD)',
        '383.285 M',
        '391.035 M',
        '410.000 M',
      ]);
    });

    it('compara empresas con un gráfico pequeño por métrica y destaca la primera', () => {
      const [seccion] = extraerSecciones({
        comparables: {
          empresas: ['Apple', 'Microsoft', 'Alphabet'],
          pe_actual: [33.1, 35.4, 23.2],
          peg: [2.9, 2.4, 1.3],
          roe: [160, 35, 30],
        },
      });

      expect(seccion.titulo).toBe('Comparativa con competidores');
      expect(seccion.graficos.map((g) => g.titulo)).toEqual([
        'PER actual (veces)',
        'PEG (veces)',
        'ROE (%)',
      ]);
      expect(seccion.graficos.every((g) => g.tipo === 'barras-h')).toBeTrue();
      expect(seccion.graficos.every((g) => g.destacarPrimera)).toBeTrue();
    });

    it('pinta la sensibilidad del DCF como matriz sombreada', () => {
      const [valoracion, sensibilidad] = extraerSecciones({
        valorizacion: {
          metodos: ['DCF (WACC 7.5%)', 'P/E Forward'],
          valor_por_accion: [210, 230],
          'upside_downside_%': [-5.1, 4],
        },
        sensibilidad_dcf: {
          tasas_descuento: ['6.5%', '7.5%', '8.5%'],
          valores_por_tasa: {
            'crecimiento_2.5%': [240, 210, 190],
            'crecimiento_3.5%': [270, 230, 200],
          },
        },
      });

      expect(valoracion.titulo).toBe('Valoración');
      expect(valoracion.graficos.map((g) => g.titulo)).toEqual([
        'Valor por acción',
        'Upside/downside (%)',
      ]);
      expect(valoracion.graficos[0].destacarPrimera).toBeFalse();

      expect(sensibilidad.titulo).toBe('Sensibilidad del DCF');
      expect(sensibilidad.graficos).toEqual([]);
      const [matriz] = sensibilidad.tablas;
      expect(matriz.columnas).toEqual(['Tasas descuento', '6.5%', '7.5%', '8.5%']);
      expect(matriz.filas[0]).toEqual(['Crecimiento 2.5 %', '240', '210', '190']);
      // 190 es el mínimo y 270 el máximo.
      expect(matriz.intensidades?.[0][2]).toBe(0);
      expect(matriz.intensidades?.[1][0]).toBe(1);
    });

    it('convierte una lista de objetos en tabla', () => {
      const [seccion] = extraerSecciones({
        riesgos: [
          { riesgo: 'Regulación', impacto: 'Alto', probabilidad: '30%', mitigation: 'Diversificar' },
          { riesgo: 'China', impacto: 'Medio', probabilidad: '20%' },
        ],
      });

      expect(seccion.titulo).toBe('Riesgos');
      expect(seccion.graficos).toEqual([]);
      expect(seccion.tablas[0].columnas).toEqual(['Riesgo', 'Impacto', 'Probabilidad', 'Mitigación']);
      expect(seccion.tablas[0].filas[1]).toEqual(['China', 'Medio', '20%', '—']);
    });

    it('acepta huecos sin datos y guarda la moneda como nota', () => {
      const [seccion] = extraerSecciones({
        deuda: {
          moneda: 'EUR',
          periodos: ['2022', '2023', '2024'],
          deuda_total_millones: [100, null, 'n/d'],
          ratio_corriente: [1.1, 1.2, 1.3],
        },
      });

      expect(seccion.notas).toEqual(['Moneda: EUR']);
      expect(seccion.graficos[0].titulo).toBe('Deuda total (millones EUR)');
      expect(seccion.graficos[0].series[0].valores).toEqual([100, null, null]);
      expect(seccion.graficos[1].titulo).toBe('Ratio corriente (veces)');
    });

    it('separa las series de la misma unidad cuando sus escalas no se parecen', () => {
      const [seccion] = extraerSecciones({
        deuda: {
          periodos: ['2023', '2024'],
          ebitda_x_deuda: [0.9, 0.8],
          ratio_corriente: [1, 0.9],
          ebitda_x_interes: [32, 45],
        },
      });

      // 45x frente a 1x dejaría los ratios pegados al eje.
      expect(seccion.graficos.map((g) => g.titulo)).toEqual([
        'Deuda y liquidez (veces)',
        'EBITDA x interés (veces)',
      ]);
      expect(seccion.graficos[0].series.length).toBe(2);
    });

    it('titula con las series un JSON que no trae el nombre de la sección', () => {
      const [seccion] = extraerSecciones({
        periodos: ['2023', '2024'],
        'margen_bruto_%': [44, 46],
        'margen_neto_%': [25, 24],
      });
      expect(seccion.graficos[0].titulo).toBe('Margen bruto y margen neto (%)');
    });

    it('no dibuja un gráfico de un solo punto, pero deja los datos en tabla', () => {
      const [seccion] = extraerSecciones({ margenes: { periodos: ['2024'], 'margen_neto_%': [24] } });
      expect(seccion.graficos).toEqual([]);
      expect(seccion.datos?.filas).toEqual([['Margen neto (%)', '24 %']]);
    });
  });

  describe('bloquesAnalisis', () => {
    it('cambia los JSON por gráficos y lee como Markdown el resto de bloques', () => {
      const bloques = bloquesAnalisis(
        [
          '### 1. RESUMEN EJECUTIVO',
          '```',
          '| Métrica | Valor |',
          '|---|---|',
          '| Calificación | B |',
          '```',
          '### 3. MÁRGENES',
          '```json',
          '{ "margenes": { "periodos": ["2023", "2024"], "margen_neto_%": [25, 24], } }',
          '```',
          '```json',
          '{ "roe": [valores] }',
          '```',
        ].join('\n')
      );

      expect(bloques.map((b) => b.tipo)).toEqual([
        'titulo',
        'tabla',
        'titulo',
        'graficos',
        'codigo',
      ]);
      const graficos = bloques[3];
      if (graficos.tipo === 'graficos') {
        expect(graficos.secciones[0].titulo).toBe('Márgenes');
      }
    });

    it('un JSON de datos sueltos se muestra como tabla de dos columnas', () => {
      const [bloque] = bloquesAnalisis(
        '```json\n{ "recomendacion": "MANTENER", "precio_target": 230 }\n```'
      );
      expect(bloque.tipo).toBe('graficos');
      if (bloque.tipo === 'graficos') {
        expect(bloque.secciones[0].tablas[0].filas).toEqual([
          ['Recomendación', 'MANTENER'],
          ['Precio target', '230'],
        ]);
      }
    });
  });
});
