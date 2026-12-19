/**
 * Configuración de Chart.js para los gráficos del análisis con ChatGPT.
 *
 * Va aparte del componente para que sea una función pura: recibe la
 * descripción de un gráfico (`GraficoIA`) y devuelve lo que necesita
 * `ChartPanelComponent`.
 */

import { Chart, ChartConfiguration, ChartType, Plugin, TooltipItem } from 'chart.js';
import {
  GraficoIA,
  UnidadSerie,
  formatearValor,
} from '../../../../core/utils/graficos-ia.utils';

/**
 * Colores de las series, en este orden. Validados para daltonismo (separación
 * ΔE ≥ 10 entre vecinos) y con contraste ≥ 3:1 sobre fondo claro. El primero es
 * el verde de la marca; las categorías que no se destacan van en gris.
 */
export const COLORES_SERIE = ['#00897b', '#e8742a', '#3a6fd8', '#d0569a'];
const GRIS = '#b3bfbd';
/** Valores negativos en una barra de potencial (upside/downside): el polo cálido. */
const NEGATIVO = '#e8742a';
const TINTA = '#5c6b68';
const REJILLA = 'rgba(12, 46, 43, 0.06)';
const FUENTE = { family: 'DM Sans', size: 11 };

export interface VistaGrafico {
  titulo: string;
  tipo: ChartType;
  datos: ChartConfiguration['data'];
  opciones: ChartConfiguration['options'];
  plugins: Plugin[];
}

function formatoEje(valor: number, unidad: UnidadSerie): string {
  const n = valor.toLocaleString('es-ES', { maximumFractionDigits: 1 });
  switch (unidad) {
    case 'pct':
      return `${n} %`;
    case 'veces':
      return `${n}x`;
    default:
      return n;
  }
}

function atenuar(color: string): string {
  return `${color}59`; // ~35 % de opacidad
}

/**
 * Escribe la cifra al final de cada barra horizontal: en un gráfico pequeño por
 * métrica es lo que se quiere leer, y así no hay que adivinarla en el eje.
 */
function cifrasEnBarras(g: GraficoIA): Plugin {
  return {
    id: 'cifrasEnBarras',
    afterDatasetsDraw(chart) {
      const { ctx, chartArea } = chart;
      ctx.save();
      ctx.font = '600 11px "DM Sans", sans-serif';
      ctx.textBaseline = 'middle';
      chart.getDatasetMeta(0).data.forEach((barra, i) => {
        const valor = g.series[0]?.valores[i];
        if (valor == null) return;
        const texto = formatearValor(valor, g.unidad);
        const ancho = ctx.measureText(texto).width;
        const { x, y, base } = barra.getProps(['x', 'y', 'base'], true);
        ctx.fillStyle = TINTA;

        if (valor >= 0) {
          if (x + 6 + ancho <= chartArea.right) {
            ctx.textAlign = 'left';
            ctx.fillText(texto, x + 6, y);
          } else {
            // No cabe tras la barra: dentro de ella, con tinta que contraste.
            const fondos = chart.data.datasets[0]?.backgroundColor;
            const fondo = Array.isArray(fondos) ? fondos[i] : fondos;
            ctx.fillStyle = fondo === GRIS ? '#0c2e2b' : '#fff';
            ctx.textAlign = 'right';
            ctx.fillText(texto, x - 6, y);
          }
        } else if (x - 6 - ancho >= chartArea.left) {
          ctx.textAlign = 'right';
          ctx.fillText(texto, x - 6, y);
        } else {
          // Pisaría el nombre de la categoría: al otro lado del cero, que está libre.
          ctx.textAlign = 'left';
          ctx.fillText(texto, base + 6, y);
        }
      });
      ctx.restore();
    },
  };
}

export function configurarGrafico(g: GraficoIA): VistaGrafico {
  const horizontal = g.tipo === 'barras-h';
  const variosColores = g.series.length > 1;
  const valoresBarras = horizontal ? (g.series[0]?.valores ?? []) : [];
  const conSigno =
    valoresBarras.some((v) => v != null && v < 0) && valoresBarras.some((v) => v != null && v > 0);

  const ejeValor = {
    beginAtZero: g.tipo !== 'linea',
    // Hueco para la cifra que se escribe al final de cada barra horizontal.
    grace: horizontal ? '30%' : 0,
    border: { display: false },
    grid: { color: REJILLA },
    ticks: {
      font: FUENTE,
      color: TINTA,
      callback: (v: string | number) => formatoEje(Number(v), g.unidad),
    },
  };
  const ejeCategoria = {
    grid: { display: false },
    ticks: { font: FUENTE, color: TINTA },
  };

  const etiquetaTooltip = (item: TooltipItem<ChartType>) => {
    const valor = horizontal ? item.parsed.x : item.parsed.y;
    const estimado = g.estimados[item.dataIndex] ? ' (est.)' : '';
    return ` ${item.dataset.label}: ${formatearValor(valor, g.unidad, g.divisa)}${estimado}`;
  };

  const opciones: ChartConfiguration['options'] = {
    indexAxis: horizontal ? 'y' : 'x',
    interaction: horizontal
      ? { mode: 'nearest', axis: 'y', intersect: false }
      : { mode: 'index', intersect: false },
    plugins: {
      legend: {
        display: variosColores,
        position: 'bottom',
        labels: {
          usePointStyle: true,
          pointStyle: 'circle',
          boxWidth: 8,
          boxHeight: 8,
          padding: 14,
          font: { family: 'DM Sans', size: 12 },
          color: TINTA,
          // El color de la serie, aunque su primer punto sea una estimación hueca.
          generateLabels: (chart) =>
            Chart.defaults.plugins.legend.labels.generateLabels(chart).map((l) => {
              const color = COLORES_SERIE[(l.datasetIndex ?? 0) % COLORES_SERIE.length];
              return { ...l, fillStyle: color, strokeStyle: color };
            }),
        },
      },
      tooltip: {
        titleFont: { family: 'DM Sans' },
        bodyFont: { family: 'DM Sans' },
        callbacks: { label: etiquetaTooltip },
      },
    },
    scales: horizontal
      ? { x: ejeValor, y: ejeCategoria }
      : { x: ejeCategoria, y: ejeValor },
  };

  const datasets = g.series.map((s, i) => {
    const color = COLORES_SERIE[i % COLORES_SERIE.length];

    if (g.tipo === 'linea') {
      return {
        label: s.etiqueta,
        data: s.valores,
        borderColor: color,
        backgroundColor: color,
        borderWidth: 2,
        tension: 0,
        spanGaps: true,
        pointRadius: 3,
        pointHoverRadius: 5,
        // Las estimaciones (2025E…) van con trazo discontinuo y punto hueco.
        pointBackgroundColor: s.valores.map((_, j) => (g.estimados[j] ? '#fff' : color)),
        segment: {
          borderDash: (ctx: { p1DataIndex: number }) =>
            g.estimados[ctx.p1DataIndex] ? [6, 4] : undefined,
        },
      };
    }

    const colores = s.valores.map((v, j) => {
      let base = color;
      if (horizontal && g.destacarPrimera && j > 0) base = GRIS;
      else if (conSigno && !g.destacarPrimera && v != null && v < 0) base = NEGATIVO;
      return g.estimados[j] ? atenuar(base) : base;
    });
    return {
      label: s.etiqueta,
      data: s.valores,
      backgroundColor: colores,
      hoverBackgroundColor: colores,
      borderRadius: 4,
      borderSkipped: 'start' as const,
      maxBarThickness: horizontal ? 22 : 28,
      barPercentage: 0.85,
      categoryPercentage: 0.8,
    };
  });

  return {
    titulo: g.titulo,
    tipo: g.tipo === 'linea' ? 'line' : 'bar',
    datos: { labels: g.etiquetas, datasets } as ChartConfiguration['data'],
    opciones,
    plugins: horizontal ? [cifrasEnBarras(g)] : [],
  };
}
