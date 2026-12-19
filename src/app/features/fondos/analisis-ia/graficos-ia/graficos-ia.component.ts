import { NgTemplateOutlet } from '@angular/common';
import { Component, computed, input } from '@angular/core';
import { SeccionIA, TablaIA } from '../../../../core/utils/graficos-ia.utils';
import { ChartPanelComponent } from '../../../../shared/charts/chart-panel.component';
import { VistaGrafico, configurarGrafico } from './graficos-ia.config';

interface VistaSeccion {
  seccion: SeccionIA;
  graficos: VistaGrafico[];
  /** Gráficos pequeños de una métrica por categoría: caben más por fila. */
  pequenos: boolean;
}

@Component({
  selector: 'app-graficos-ia',
  standalone: true,
  imports: [ChartPanelComponent, NgTemplateOutlet],
  templateUrl: './graficos-ia.component.html',
  styleUrl: './graficos-ia.component.css',
})
export class GraficosIaComponent {
  readonly secciones = input.required<SeccionIA[]>();

  readonly vistas = computed<VistaSeccion[]>(() =>
    this.secciones().map((seccion) => ({
      seccion,
      graficos: seccion.graficos.map(configurarGrafico),
      pequenos: seccion.graficos.some((g) => g.tipo === 'barras-h'),
    }))
  );

  /** Sombreado de una celda de matriz: más intenso cuanto mayor es el valor. */
  fondo(tabla: TablaIA, fila: number, columna: number): string | null {
    const intensidad = tabla.intensidades?.[fila]?.[columna - 1];
    if (intensidad == null) return null;
    return `rgba(0, 137, 123, ${(0.06 + intensidad * 0.4).toFixed(2)})`;
  }
}
