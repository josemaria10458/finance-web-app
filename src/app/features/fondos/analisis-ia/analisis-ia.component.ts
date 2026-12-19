import { DatePipe, NgTemplateOutlet } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { AnalisisIA } from '../../../core/models';
import { MercadoService } from '../../../core/services/mercado.service';
import { bloquesAnalisis } from '../../../core/utils/graficos-ia.utils';
import { GraficosIaComponent } from './graficos-ia/graficos-ia.component';

@Component({
  selector: 'app-analisis-ia',
  standalone: true,
  imports: [DatePipe, GraficosIaComponent, MatIconModule, NgTemplateOutlet],
  templateUrl: './analisis-ia.component.html',
  styleUrl: './analisis-ia.component.css',
})
export class AnalisisIaComponent {
  private readonly mercado = inject(MercadoService);

  /** Símbolo de Yahoo de la acción a analizar. */
  readonly simbolo = input.required<string>();

  readonly cargando = signal(false);
  readonly error = signal<string | null>(null);
  readonly resultado = signal<AnalisisIA | null>(null);

  readonly bloques = computed(() => {
    const r = this.resultado();
    return r ? bloquesAnalisis(r.texto) : [];
  });

  /** Descarta la respuesta de una petición que ya no es la última. */
  private peticion = 0;

  constructor() {
    // Al abrir la ficha de una acción se pide el análisis sin esperar a que se
    // pulse nada. La ficha sigue montada al abrir otra acción: el análisis de la
    // anterior no debe quedarse a la vista ni acabar mostrándose bajo la nueva.
    effect(() => {
      this.simbolo();
      untracked(() => {
        this.reiniciar();
        void this.analizar();
      });
    });
  }

  async analizar(): Promise<void> {
    if (this.cargando()) return;
    const id = ++this.peticion;
    this.cargando.set(true);
    this.error.set(null);
    try {
      const resultado = await this.mercado.analizarConIA(this.simbolo());
      if (id !== this.peticion) return;
      this.resultado.set(resultado);
    } catch (e) {
      if (id !== this.peticion) return;
      this.error.set(
        e instanceof Error ? e.message : 'No se pudo generar el análisis.'
      );
    } finally {
      if (id === this.peticion) this.cargando.set(false);
    }
  }

  ocultar(): void {
    this.resultado.set(null);
  }

  private reiniciar(): void {
    this.peticion++;
    this.cargando.set(false);
    this.error.set(null);
    this.resultado.set(null);
  }
}
